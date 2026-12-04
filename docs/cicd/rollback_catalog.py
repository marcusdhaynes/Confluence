"""Read-only evidence checks for retained qualified artifacts.
The catalog's digests cover outer GitHub artifact archives, not inner packages.
"""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[2]
CATALOG = json.loads((ROOT / 'docs/cicd/rollback_catalog.json').read_text())


def api(path):
    return json.loads(subprocess.check_output(['gh', 'api', path], text=True, timeout=25))


def check_catalog():
    repo = os.environ['GITHUB_REPOSITORY']
    if repo != 'marcusdhaynes/Confluence':
        raise ValueError('Unexpected repository')
    now = dt.datetime.now(dt.timezone.utc)
    ids = set()
    for expected in CATALOG['artifacts']:
        if expected['id'] in ids:
            raise ValueError('Duplicate artifact identity')
        ids.add(expected['id'])
        actual = api(f"repos/{repo}/actions/artifacts/{expected['id']}")
        run = actual['workflow_run']
        for a, b in [('id','id'), ('name','name'), ('size_in_bytes','bytes'), ('digest','outer_digest'), ('expires_at','expires_at')]:
            assert actual[a] == expected[b], (expected['name'], a)
        assert run['id'] == expected['run'] and run['head_sha'] == expected['source']
        assert not actual['expired']
        remaining = (dt.datetime.fromisoformat(actual['expires_at'].replace('Z','+00:00')) - now).total_seconds()
        assert remaining > 0
        print('PASS retained identity', expected['scope'], expected['id'], expected['name'], 'hours_remaining', round(remaining/3600, 1))
        if remaining < 86400:
            print('::warning::Artifact expires within 24 hours: '+expected['name'])
    r = CATALOG['public_release']
    release = api(f"repos/{repo}/releases/tags/{r['tag']}")
    tag = api(f"repos/{repo}/git/ref/tags/{r['tag']}")['object']
    assert tag['type']=='commit' and tag['sha']==r['source']
    assert release['tag_name']==r['tag'] and not release['draft']
    matches = [a for a in release['assets'] if a['name']==r['name']]
    assert len(matches)==1 and matches[0]['size']==r['bytes'] and matches[0]['digest']==r['digest']
    print('PASS existing public release identity',r['tag'],r['source'])


def check_pages(archive):
    # Do not extract any tar member. Require exact tracked web inventory and bytes.
    tree = subprocess.check_output(['git','rev-parse','HEAD:web'],text=True,cwd=ROOT).strip()
    assert tree==CATALOG['web_tree'], 'Current web tree differs from preserved Pages revision'
    tracked = subprocess.check_output(['git','ls-files','-z','web/'],cwd=ROOT).decode().split('\0')
    expected = {p.removeprefix('web/'): hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in tracked if p}
    actual = {}
    with tarfile.open(archive,'r:*') as tar:
        for entry in tar:
            name = entry.name.removeprefix('./')
            if entry.isdir():
                if name not in ('','.'):
                    assert not name.startswith('/') and '..' not in Path(name).parts
                continue
            assert entry.isfile() and name in expected and name not in actual, 'Unexpected Pages entry: '+name
            with tar.extractfile(entry) as stream:
                actual[name] = hashlib.file_digest(stream,'sha256').hexdigest()
    assert actual==expected, 'Pages archive does not match tracked content'
    print('PASS archived Pages bytes',len(actual),'files',tree)
    proof={'source':CATALOG['original_pages']['source'],
           'web_tree':tree,'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'files':actual}
    recorded = archive.parent/'pages-proof.json'
    assert recorded.is_file(), 'Original archive proof missing'
    assert json.loads(recorded.read_text()) == proof, 'Original archive proof differs from independently recomputed evidence'
    print('PASS original archive proof and SHA-256', proof['archive_sha256'])


if __name__=='__main__':
    import sys
    if len(sys.argv)==2:
        check_pages(Path(sys.argv[1]))
    elif len(sys.argv)==1:
        check_catalog()
    else:
        raise SystemExit('Supply optional Pages archive path')
