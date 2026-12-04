"""Read-only package inventory and SHA-256 provenance checks for CI."""
import argparse
import hashlib
import json
import pathlib
import tempfile

PREFIX = 'Confluence-0.1.0-alpha-'
TARGETS = {'windows-x64': ('-portable.zip', '-setup.exe'),
           'linux-x64': ('-portable.tar.gz', '.deb'),
           'linux-arm64': ('-portable.tar.gz', '.deb'),
           'macos-x64': ('-portable.tar.gz', '.dmg'),
           'macos-arm64': ('-portable.tar.gz', '.dmg')}


def inventory(root, target):
    expected = {PREFIX + target + suffix for suffix in TARGETS[target]}
    entries = list(root.iterdir())
    found = {p.name for p in entries if p.is_file() and not p.is_symlink() and p.stat().st_size > 0}
    if found != expected or len(entries) != len(expected):
        raise ValueError(f'Incorrect package inventory: missing={expected-found}, extra={found-expected}')
    result = []
    for name in sorted(expected):
        path = root / name
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b''):
                digest.update(chunk)
        result.append({'name': name, 'bytes': path.stat().st_size, 'sha256': digest.hexdigest()})
    return result


def self_test():
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder)
        for target, suffixes in TARGETS.items():
            files = [root / (PREFIX + target + suffix) for suffix in suffixes]
            for path in files:
                path.write_bytes(b'fixture')
            result = inventory(root, target)
            assert len(result) == 2 and all(x['sha256'] == hashlib.sha256(b'fixture').hexdigest() for x in result)
            files[0].write_bytes(b'')
            try:
                inventory(root, target)
            except ValueError:
                pass
            else:
                raise AssertionError('empty package accepted')
            files[0].write_bytes(b'fixture')
            extra = root / 'unexpected'
            extra.write_bytes(b'extra')
            try:
                inventory(root, target)
            except ValueError:
                pass
            else:
                raise AssertionError('extra package accepted')
            extra.unlink()
            for path in files:
                path.unlink()
    print('PASS: five target inventories, exact SHA-256, empty and extra package rejection')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--self-test', action='store_true')
    p.add_argument('--root', type=pathlib.Path)
    p.add_argument('--target', choices=TARGETS)
    p.add_argument('--sha')
    p.add_argument('--run-id')
    p.add_argument('--out', type=pathlib.Path)
    a = p.parse_args()
    if a.self_test:
        self_test()
    elif all((a.root, a.target, a.sha, a.run_id, a.out)):
        evidence = {'source_sha': a.sha, 'run_id': a.run_id, 'target': a.target,
                    'packages': inventory(a.root, a.target)}
        a.out.write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    else:
        p.error('provide all provenance arguments or --self-test')
