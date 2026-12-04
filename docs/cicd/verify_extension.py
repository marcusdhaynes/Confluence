#!/usr/bin/env python3
"""Offline integrity verification for an existing Confluence native .mext.
Does not install, execute, modify, or publish anything.
"""
import argparse
import hashlib
import io
import json
import pathlib
import re
import zipfile


def verify(package, expected):
    if not re.fullmatch(r'[0-9a-fA-F]{64}', expected):
        raise ValueError('Expected package SHA-256 must be a full hex digest')
    if len(package) > 40 * 1024 * 1024:
        raise ValueError('Package exceeds verification size limit')
    digest = hashlib.sha256(package).hexdigest()
    if digest != expected.lower():
        raise ValueError('Package SHA-256 mismatch')
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        entries = archive.infolist()
        files = [entry.filename for entry in entries if not entry.is_dir()]
        required = {'manifest.json', 'content.js', 'native/ConfluenceHost.exe'}
        if len(files) != len(required) or set(files) != required:
            raise ValueError('Unexpected, duplicate or missing package files')
        if any(entry.filename not in required | {'native/'} for entry in entries):
            raise ValueError('Unexpected archive entry')
        if any(entry.file_size > 32 * 1024 * 1024 for entry in entries):
            raise ValueError('Archive entry exceeds extension limit')
        if archive.testzip() is not None:
            raise ValueError('Archive CRC verification failed')
        manifest = json.loads(archive.read('manifest.json').decode('utf-8-sig'))
        companion = manifest['minternet']['nativeCompanion']
        if companion['file'] != 'native/ConfluenceHost.exe':
            raise ValueError('Unexpected native companion path')
        executable = archive.read(companion['file'])
        if not executable.startswith(b'MZ'):
            raise ValueError('Companion is not a Windows executable')
        executable_hash = hashlib.sha256(executable).hexdigest()
        if executable_hash != companion['sha256'].lower():
            raise ValueError('Native companion SHA-256 mismatch')
        if not archive.read('content.js').strip():
            raise ValueError('Empty extension content script')
    return {'package_sha256': digest, 'native_sha256': executable_hash,
            'package_bytes': len(package), 'version': manifest.get('version'),
            'files': sorted(files)}


def self_test():
    def fixture(extra=None, wrong_hash=False):
        data = io.BytesIO()
        executable = b'MZ synthetic test fixture, not executable code'
        manifest = {'version': '2.0.4', 'minternet': {'nativeCompanion': {
            'file': 'native/ConfluenceHost.exe', 'sha256': '0'*64 if wrong_hash else hashlib.sha256(executable).hexdigest()}}}
        with zipfile.ZipFile(data, 'w') as archive:
            archive.writestr('manifest.json', json.dumps(manifest))
            archive.writestr('content.js', '// fixture')
            archive.writestr('native/ConfluenceHost.exe', executable)
            if extra:
                archive.writestr(extra, 'unexpected')
        return data.getvalue()
    good = fixture()
    assert verify(good, hashlib.sha256(good).hexdigest())['version'] == '2.0.4'
    for package, digest in [(good, '0'*64), (fixture('../escape'), None),
                            (fixture(wrong_hash=True), None)]:
        try:
            verify(package, digest or hashlib.sha256(package).hexdigest())
        except ValueError:
            pass
        else:
            raise AssertionError('Invalid package accepted')
    print('PASS: package digest, exact inventory, path escape and companion digest')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', nargs='?', type=pathlib.Path)
    parser.add_argument('expected_sha256', nargs='?')
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.package and args.expected_sha256:
        if args.package.stat().st_size > 40 * 1024 * 1024:
            parser.error('Package exceeds verification size limit')
        print(json.dumps(verify(args.package.read_bytes(), args.expected_sha256), indent=2))
    else:
        parser.error('Supply package and trusted SHA-256, or --self-test')
