"""Restore only verified regular files to a new, empty, isolated directory."""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import tarfile
import tempfile
import argparse

from rollback_catalog import check_pages


def restore(archive, proof, destination):
    if destination.exists():
        raise ValueError('Restore destination already exists')
    expected = proof['files']
    if not expected or hashlib.sha256(archive.read_bytes()).hexdigest() != proof['archive_sha256']:
        raise ValueError('Archive digest mismatch or empty inventory')
    files = {}
    with tarfile.open(archive, 'r:*') as tar:
        for member in tar:
            name = member.name.removeprefix('./')
            if member.isdir():
                if name not in ('', '.'):
                    path = PurePosixPath(name)
                    if path.is_absolute() or '..' in path.parts or '\\' in name:
                        raise ValueError('Unsafe directory')
                continue
            path = PurePosixPath(name)
            if (not member.isfile() or path.is_absolute() or '..' in path.parts or '\\' in name
                    or str(path) != name or name not in expected or name in files or member.size > 2*1024*1024):
                raise ValueError('Unexpected archive member: ' + name)
            with tar.extractfile(member) as stream:
                data = stream.read()
            if hashlib.sha256(data).hexdigest() != expected[name]:
                raise ValueError('File digest mismatch: ' + name)
            files[name] = data
    if set(files) != set(expected):
        raise ValueError('Incomplete inventory')
    destination.mkdir()
    for name, data in files.items():
        p = destination / name
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open('xb') as stream:
            stream.write(data)
    assert {str(p.relative_to(destination)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in destination.rglob('*') if p.is_file()} == expected
    print('PASS restored', len(files), 'files into fresh directory')


def self_test():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        archive = root/'test.tar'
        for scenario in ('valid','missing','extra','traversal','symlink','duplicate','wrong-file','wrong-archive'):
            with tarfile.open(archive,'w') as tar:
                data = b'correct' if scenario != 'wrong-file' else b'altered'
                def put(name, data):
                    entry = tarfile.TarInfo(name)
                    entry.size = len(data)
                    tar.addfile(entry,io.BytesIO(data))
                if scenario != 'missing':
                    put('index.html',data)
                if scenario == 'extra': put('extra',b'x')
                if scenario == 'traversal': put('../escape',b'x')
                if scenario == 'duplicate': put('index.html',data)
                if scenario == 'symlink':
                    link=tarfile.TarInfo('link'); link.type=tarfile.SYMTYPE; link.linkname='../escape'; tar.addfile(link)
            proof={'files':{'index.html':hashlib.sha256(b'correct').hexdigest()},
                   'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}
            if scenario=='wrong-archive': proof['archive_sha256']='0'*64
            out=root/scenario
            try:
                restore(archive,proof,out)
            except ValueError:
                assert scenario!='valid' and not out.exists(),scenario
            else:
                assert scenario=='valid',scenario
            print('PASS restore fixture',scenario)
        try:
            restore(archive,proof,root/'valid')
        except ValueError:
            print('PASS existing destination rejected')
        else:
            raise AssertionError('Existing destination accepted')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test',action='store_true')
    parser.add_argument('archive',nargs='?',type=Path)
    parser.add_argument('destination',nargs='?',type=Path)
    args=parser.parse_args()
    if args.self_test: self_test()
    elif args.archive and args.destination:
        check_pages(args.archive)
        restore(args.archive,json.loads((args.archive.parent/'pages-proof.json').read_text()),args.destination)
    else: parser.error('supply archive and destination or --self-test')
