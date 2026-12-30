# -*- encoding: utf-8 -*-
import base64
from io import BytesIO
import json
import tarfile
import unittest
from unittest.mock import patch

import hepdata_converter_ws


def _make_tar_gz_base64(filename, content_bytes):
    buf = BytesIO()
    with tarfile.open(mode='w:gz', fileobj=buf) as tar:
        info = tarfile.TarInfo(name=filename)
        info.size = len(content_bytes)
        tar.addfile(info, BytesIO(content_bytes))
    return base64.b64encode(buf.getvalue()).decode('utf-8')


class ConvertErrorHandlingTestCase(unittest.TestCase):
    def setUp(self):
        self.app = hepdata_converter_ws.create_app()
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()

    def test_convert_failure_returns_400_with_message(self):
        payload = _make_tar_gz_base64('submission.yaml', b'invalid: yaml')
        with patch('hepdata_converter_ws.api.hepdata_converter.convert',
                   side_effect=RuntimeError('YAML did not pass validation')):
            r = self.client.get(
                '/convert',
                data=json.dumps({
                    'input': payload,
                    'options': {'input_format': 'yaml', 'output_format': 'csv'},
                }),
                headers={'content-type': 'application/json'},
            )
        self.assertEqual(r.status_code, 400)
        self.assertIn('YAML did not pass validation', r.data.decode('utf-8'))

    def test_invalid_payload_returns_400(self):
        r = self.client.get(
            '/convert',
            data=json.dumps({'options': {}}),
            headers={'content-type': 'application/json'},
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('Invalid request payload', r.data.decode('utf-8'))

    @patch('hepdata_converter_ws.api.hepdata_converter.convert')
    def test_invalid_options_return_400_before_conversion(self, convert):
        payload = _make_tar_gz_base64('submission.yaml', b'data')
        for options in (None, False, 0, '', [], ['csv']):
            with self.subTest(options=options):
                response = self.client.get('/convert', json={'input': payload, 'options': options})
                self.assertEqual(response.status_code, 400)
                self.assertIn(b'"options"', response.data)
                convert.assert_not_called()

    @patch('hepdata_converter_ws.api.hepdata_converter.convert')
    def test_empty_options_use_converter_defaults(self, convert):
        payload = _make_tar_gz_base64('submission.yaml', b'data')
        response = self.client.get('/convert', json={'input': payload, 'options': {}})
        self.assertEqual(response.status_code, 200)
        convert.assert_called_once()
        self.assertEqual(convert.call_args[0][2], {})

    def test_invalid_output_format_and_filename_return_400(self):
        payload = _make_tar_gz_base64('submission.yaml', b'data')
        for field in ('output_format', 'filename'):
            for value in (None, False, 7, [], {}, 'nested/name'):
                with self.subTest(field=field, value=value):
                    response = self.client.get('/convert', json={'input': payload, 'options': {field: value}})
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(field.encode(), response.data)

    @patch('hepdata_converter_ws.api.hepdata_converter.convert')
    @patch.object(tarfile.TarFile, 'extractall')
    def test_invalid_archive_members_return_400_before_extraction(self, extractall, convert):
        cases = (
            ('../sibling/data.yaml', tarfile.REGTYPE),
            ('tables/../data.yaml', tarfile.REGTYPE),
            ('/data.yaml', tarfile.REGTYPE),
            (r'..\data.yaml', tarfile.REGTYPE),
            (r'C:\data.yaml', tarfile.REGTYPE),
            ('shortcut', tarfile.SYMTYPE),
            ('alias', tarfile.LNKTYPE),
            ('pipe', tarfile.FIFOTYPE),
        )
        for name, kind in cases:
            with self.subTest(name=name, kind=kind):
                buf = BytesIO()
                with tarfile.open(mode='w:gz', fileobj=buf) as tar:
                    tar.addfile(tarfile.TarInfo('submission.yaml'))
                    member = tarfile.TarInfo(name)
                    member.type = kind
                    if member.islnk() or member.issym():
                        member.linkname = 'submission.yaml'
                    tar.addfile(member)
                payload = base64.b64encode(buf.getvalue()).decode('ascii')
                response = self.client.get('/convert', json={'input': payload, 'options': {}})
                self.assertEqual(response.status_code, 400)
                self.assertIn(b'Invalid input archive', response.data)
                extractall.assert_not_called()
                convert.assert_not_called()

    def test_invalid_archive_returns_400(self):
        r = self.client.get(
            '/convert',
            data=json.dumps({'input': 'not-valid-base64!!!', 'options': {}}),
            headers={'content-type': 'application/json'},
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn('Invalid input archive', r.data.decode('utf-8'))


if __name__ == '__main__':
    unittest.main()
