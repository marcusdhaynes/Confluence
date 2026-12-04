"""Compare retained installer payloads against the exact qualified portable archive.

Only run after source/run and package SHA-256 verification. Never execute the app.
Windows installation is confined to an ephemeral hosted runner; macOS is read-only.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import stat
import tarfile
import tempfile
import zipfile


def digest(f):
    return hashlib.file_digest(f,'sha256').hexdigest()


def relative(name, prefix):
    assert name.startswith(prefix), name
    rel=name[len(prefix):]
    p=PurePosixPath(rel)
    assert rel and not p.is_absolute() and str(p)==rel and '..' not in p.parts and '\\' not in rel and ':' not in rel, name
    return rel


def compare(archive, installed, target, source):
    expected={}
    mac=target.startswith('macos')
    prefix='Confluence.app/' if mac else 'Confluence/'
    if mac:
        with tarfile.open(archive,'r:gz') as tar:
            for m in tar:
                if m.isdir(): continue
                name=relative(m.name,prefix)
                assert name not in expected, name
                if m.issym():
                    expected[name]=('link',m.linkname)
                elif m.isfile() or m.islnk():
                    with tar.extractfile(m) as f: expected[name]=('file',digest(f))
                else: raise ValueError('Unsupported member '+m.name)
    else:
        with zipfile.ZipFile(archive) as z:
            for m in z.infolist():
                if m.is_dir(): continue
                name=relative(m.filename,prefix)
                assert name not in expected and not stat.S_ISLNK(m.external_attr >> 16),name
                with z.open(m) as f: expected[name]=('file',digest(f))
    assert expected
    metadata=installed/('Contents/Resources' if mac else '')
    assert json.loads((metadata/'BUILD.json').read_text())=={'tag':'preview-'+source[:12],'commit':source,'version':'0.1.0-alpha'}
    assert (metadata/'VERSION').read_text().strip()=='0.1.0-alpha'
    required=('Contents/MacOS/Confluence','Contents/MacOS/confluence-native-probe','Contents/Resources/BUILD.json','Contents/Resources/VERSION') if mac else ('Confluence.exe','confluence-native-probe.exe','BUILD.json','VERSION')
    assert set(required)<=set(expected)
    for name,(kind,value) in expected.items():
        p=installed/name
        if kind=='link':
            import os
            assert p.is_symlink() and os.readlink(p)==value, name
        else:
            assert p.is_file() and not p.is_symlink(), name
            with p.open('rb') as f: assert digest(f)==value, 'Payload mismatch: '+name
    print('PASS installer payload matches portable archive',target,source,'0.1.0-alpha',len(expected),'entries',flush=True)


def self_test():
    source='a'*40
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        payload=root/'installed'
        payload.mkdir()
        files={'Confluence.exe':b'executable','confluence-native-probe.exe':b'native','VERSION':b'0.1.0-alpha\n','BUILD.json':json.dumps({'tag':'preview-'+source[:12],'commit':source,'version':'0.1.0-alpha'}).encode()}
        archive=root/'portable.zip'
        with zipfile.ZipFile(archive,'w') as z:
            for name,data in files.items():
                z.writestr('Confluence/'+name,data)
                (payload/name).write_bytes(data)
        compare(archive,payload,'windows-x64',source)
        for scenario in ('corrupt','missing','wrong-source'):
            p=payload/'Confluence.exe'
            if scenario=='corrupt': p.write_bytes(b'changed')
            if scenario=='missing': p.unlink()
            try:
                compare(archive,payload,'windows-x64','b'*40 if scenario=='wrong-source' else source)
            except AssertionError:
                print('PASS rejects',scenario)
            else:
                raise AssertionError('Unexpected acceptance '+scenario)
            p.write_bytes(files[p.name])
        try: relative('Confluence/../escape','Confluence/')
        except AssertionError: print('PASS rejects traversal')
        else: raise AssertionError('Traversal accepted')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--self-test',action='store_true')
    p.add_argument('archive',nargs='?',type=Path)
    p.add_argument('installed',nargs='?',type=Path)
    p.add_argument('target',nargs='?',choices=['windows-x64','macos-x64','macos-arm64'])
    p.add_argument('source',nargs='?')
    a=p.parse_args()
    if a.self_test: self_test()
    elif all((a.archive,a.installed,a.target,a.source)): compare(a.archive,a.installed,a.target,a.source)
    else: p.error('supply archive, installed, target and source or --self-test')
