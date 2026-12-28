# -*- encoding: utf-8 -*-
import base64
from io import BytesIO
import json
import sys
import tarfile
import types
import unittest
from unittest.mock import patch

# Allow running error-handling unit tests without optional runtime backends installed.
if 'sentry_sdk' not in sys.modules:
    try:
        import sentry_sdk  # noqa: F401
    except ImportError:
        sentry_mod = types.ModuleType('sentry_sdk')
        sentry_mod.init = lambda *args, **kwargs: None
        integrations_mod = types.ModuleType('sentry_sdk.integrations')
        flask_int_mod = types.ModuleType('sentry_sdk.integrations.flask')
        flask_int_mod.FlaskIntegration = lambda *args, **kwargs: None
        sys.modules['sentry_sdk'] = sentry_mod
        sys.modules['sentry_sdk.integrations'] = integrations_mod
        sys.modules['sentry_sdk.integrations.flask'] = flask_int_mod

if 'hepdata_converter' not in sys.modules:
    try:
        import hepdata_converter  # noqa: F401
    except ImportError:
        hc_mod = types.ModuleType('hepdata_converter')
        hc_mod.convert = lambda *args, **kwargs: None
        sys.modules['hepdata_converter'] = hc_mod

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
