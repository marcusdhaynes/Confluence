"""Read-only public-release updater qualification on disposable hosted runners.

Exercise the original updater without mocking downloads, selection, extraction,
the packaged executable self-test or rollback pointer. Never publish a release.
"""
import hashlib
import json
import os
from pathlib import Path
import platform
import stat
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'native'))
import update

OLD='336df674e5efd0d9bd4a91c99dad99ec65d5b667'
NEW='fc556bc0fb10f1efe63d0bcb392f8477a2f16e16'


def tag(sha):
    return 'preview-'+sha[:12]


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def snapshot(root):
    result={}
    for path in sorted(root.rglob('*')):
        name=path.relative_to(root).as_posix()
        if path.is_symlink():
            result[name]=('link',os.readlink(path))
        elif path.is_file():
            result[name]=('file',path.stat().st_size,sha256(path),stat.S_IMODE(path.stat().st_mode))
    assert result
    return result


def release(rows,sha):
    matches=[r for r in rows if r['tag_name']==tag(sha)]
    assert len(matches)==1
    r=matches[0]
    assert r['prerelease'] and not r['draft'] and r['published_at']
    ref=json.loads(update.fetch('https://api.github.com/repos/'+update.REPO+'/git/ref/tags/'+tag(sha),65536))
    assert ref['object']['type']=='commit' and ref['object']['sha']==sha
    return r


def portable(row,target,ext):
    name='Confluence-0.1.0-alpha-'+target+'-portable'+ext
    matches=[a for a in row['assets'] if a['name']==name]
    sums=[a for a in row['assets'] if a['name']=='SHA256SUMS.txt']
    assert len(matches)==len(sums)==1
    asset=matches[0]
    assert 0<asset['size']<=update.MAX_ARCHIVE
    return {'tag':row['tag_name'],'name':name,'size':asset['size'],
            'url':update.asset_url(row['tag_name'],asset),'sums':update.asset_url(row['tag_name'],sums[0])}


def main():
    assert os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted', 'Hosted runner required'
    system=platform.system()
    target,ext=update.platform_tag()
    assert target==os.environ['EXPECTED_TARGET']
    rows=json.loads(update.fetch(update.API,4*1024*1024))
    oldrow,newrow=release(rows,OLD),release(rows,NEW)
    old=portable(oldrow,target,ext)
    expected=portable(newrow,target,ext)
    assert update.select_release(rows,tag(OLD))==expected
    with tempfile.TemporaryDirectory(prefix='confluence-published-update-') as folder:
        parent=Path(folder)
        archive=parent/old['name']
        digest=update.checksum(update.fetch(old['sums'],65536),old['name'])
        with archive.open('xb') as output:
            size,actual=update.fetch(old['url'],update.MAX_ARCHIVE,output)
        assert size==old['size'] and actual==digest
        olddir=parent/'previous'
        olddir.mkdir()
        oldroot=update.extract(archive,olddir,system)
        previous=update.executable(oldroot,system)
        assert previous.is_file()
        assert update.read_build(previous.parent)=={'tag':tag(OLD),'commit':OLD,'version':'0.1.0-alpha'}
        before=snapshot(olddir)
        print('PASS actual previous public archive',target,OLD,size,digest,len(before),'entries',flush=True)
        candidate=update.check(previous.parent)
        assert candidate==expected, 'Published release selection differs from pinned pair; inspect live history'
        # Calls actual HTTPS downloads, published checksum verification,
        # safe extraction, packaged --self-test and atomic staging.
        current=update.stage_release(candidate,parent,previous,system)
        assert current.is_file() and current!=previous
        assert update.read_build(current.parent)=={'tag':tag(NEW),'commit':NEW,'version':'0.1.0-alpha'}
        assert update.previous_build(current.parent)==previous.resolve()
        assert update.check(current.parent) is None
        assert snapshot(olddir)==before, 'Original installation changed'
        newdir=parent/('Confluence-'+tag(NEW))
        installed=snapshot(newdir)
        try:
            update.stage_release(candidate,parent,previous,system)
        except FileExistsError:
            pass
        else:
            raise AssertionError('Existing staged release was overwritten')
        assert snapshot(newdir)==installed and snapshot(olddir)==before
        assert not list(parent.glob('.confluence-stage-*')), 'Temporary staging remains'
        print('PASS actual public update and packaged self-test',target,NEW,expected['size'],len(installed),'entries',flush=True)
        print('PASS previous-build pointer, previous installation unchanged, no newer release and overwrite refusal',flush=True)


if __name__=='__main__':
    main()
