# -*- encoding: utf-8 -*-
from io import BytesIO
import base64
import os
from pathlib import PureWindowsPath
import tarfile
import tempfile
from flask.globals import request
from flask.wrappers import Response
import hepdata_converter
import shutil
from flask import current_app, Blueprint, render_template
api = Blueprint('api', __name__)

__author__ = 'Michał Szostak'

SINGLEFILE_FORMATS = ['root', 'yoda', 'yoda1', 'yoda.h5']


@api.route('/debug-sentry')
def trigger_error():
    raise Exception('Testing that Sentry picks up this error')


@api.route('/ping', methods=['GET'])
def ping():
    return Response('OK')


def _extract_archive(archive, destination):
    """Validate every member before extracting into a fresh directory."""
    for member in archive:
        # PureWindowsPath understands both separators and drive prefixes even
        # on Linux, so the same archive is accepted or rejected on every host.
        path = PureWindowsPath(member.name)
        if path.anchor or '..' in path.parts or not (member.isfile() or member.isdir()):
            raise ValueError('Expected regular files and directories with relative paths.')
    # Older supported Python versions lack tarfile's data filter.
    if hasattr(tarfile, 'data_filter'):
        archive.extractall(path=destination, filter='data')
    else:
        archive.extractall(path=destination)


@api.route('/convert', methods=['GET'])
def convert():
    kwargs = request.get_json(force=True, silent=True)
    if not isinstance(kwargs, dict) or 'input' not in kwargs or 'options' not in kwargs:
        return Response('Invalid request payload: expected JSON object with "input" and "options".',
                        status=400, mimetype='text/plain')

    input_tar = kwargs['input']
    options = kwargs['options']
    if not isinstance(options, dict):
        return Response('Invalid request payload: "options" must be a JSON object.',
                        status=400, mimetype='text/plain')

    archive_name = options.get('filename', 'hepdata-converter-ws-data')
    output_format = options.get('output_format', '')

    for field, value in (('filename', archive_name), ('output_format', output_format)):
        if not isinstance(value, str) or value in ('.', '..') or any(c in value for c in '/\\:\x00'):
            return Response(f'Invalid request payload: "{field}" must be a string without path components.',
                            status=400, mimetype='text/plain')

    output, os_handle = BytesIO(), None
    if output_format.lower() in SINGLEFILE_FORMATS or 'table' in options:
        os_handle, tmp_output = tempfile.mkstemp(suffix='.'+output_format if output_format else '')
    else:
        tmp_output = tempfile.mkdtemp()

    tmp_dir = tempfile.mkdtemp()
    try:
        conversion_input = os.path.abspath(tmp_dir)
        conversion_output = os.path.abspath(tmp_output)

        try:
            with tarfile.open(mode="r:gz", fileobj=BytesIO(base64.b64decode(input_tar))) as tar:
                _extract_archive(tar, conversion_input)
        except Exception as exc:
            current_app.logger.error('Failed to unpack conversion input: %s', exc)
            return Response(f'Invalid input archive: {exc}', status=400, mimetype='text/plain')

        # one file - treat it as one file input format
        walked = list(os.walk(tmp_dir))
        if len(walked) == 1 and len(walked[0][2]) == 1:
            path, dirs, files = walked[0]
            conversion_input = os.path.join(path, files[0])
        else:
            conversion_input = conversion_input + '/' + archive_name + '/'

        try:
            hepdata_converter.convert(conversion_input,
                                      conversion_output,
                                      options)
        except Exception as exc:
            current_app.logger.error('Conversion failed: %s', exc)
            return Response(str(exc), status=400, mimetype='text/plain')

        if not os.path.isdir(conversion_output):
            output_format = output_format[:-1] if output_format == 'yoda1' else output_format
            archive_name = archive_name + '.' + output_format

        with tarfile.open(mode='w:gz', fileobj=output) as tar:
            tar.add(conversion_output, arcname=archive_name)

    finally:
        if os_handle:
            os.fdopen(os_handle).close()
            if os.path.exists(tmp_output):
                os.remove(tmp_output)
        shutil.rmtree(tmp_dir, ignore_errors=True)
        shutil.rmtree(tmp_output, ignore_errors=True)

    return Response(output.getvalue(), mimetype='application/x-gzip')
