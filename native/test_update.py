import io
import pathlib
import tarfile
import tempfile
import unittest
import zipfile
from update import select_release,checksum,extract,safe_name,platform_tag,asset_url,REPO

def release(tag,date,platform='windows-x64',ext='.zip'):
    def asset(name,size):return {'name':name,'size':size,'browser_download_url':'https://github.com/'+REPO+'/releases/download/'+tag+'/'+name}
    return {'tag_name':tag,'published_at':date,'prerelease':True,'draft':False,'assets':[asset('Confluence-0.1.0-alpha-'+platform+'-portable'+ext,123),asset('SHA256SUMS.txt',500)]}
class Updates(unittest.TestCase):
    def test_newer_only_and_platform_selection(self):
        current='preview-aaaaaaaaaaaa'
        old=release(current,'2026-01-01T00:00:00Z')
        new=release('preview-bbbbbbbbbbbb','2026-01-02T00:00:00Z')
        self.assertEqual(select_release([new,old],current,'Windows','AMD64')['tag'],new['tag_name'])
        self.assertIsNone(select_release([old],current,'Windows','AMD64'))
        self.assertIsNone(select_release([new,old],current,'Linux','x86_64'))
        with self.assertRaises(ValueError):select_release([new],'preview-cccccccccccc','Windows','AMD64')
        new['assets'][0]['browser_download_url']='https://example.org/file'
        with self.assertRaises(ValueError):select_release([new,old],current,'Windows','AMD64')
    def test_checksums(self):
        line=('a'*64+'  app.zip\n').encode()
        self.assertEqual(checksum(line,'app.zip'),'a'*64)
        with self.assertRaises(ValueError):checksum(line*2,'app.zip')
    def test_zip_traversal_and_duplicate_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);archive=root/'test.zip';dest=root/'dest';dest.mkdir()
            for bad in ['Confluence/../escape','Confluence/C:stream','Confluence/CON','Confluence/a\\b']:
                with zipfile.ZipFile(archive,'w') as z:
                    # Write raw ZIP names consistently even on Windows, where ZipInfo normalizes backslashes.
                    info=zipfile.ZipInfo(bad.replace('\\','/'));info.filename=bad;info.orig_filename=bad
                    z.writestr(info,b'bad')
                with self.assertRaises(ValueError):extract(archive,dest,'Windows')
            with zipfile.ZipFile(archive,'w') as z:z.writestr('Confluence/Confluence.exe',b'exe')
            self.assertEqual((extract(archive,dest,'Windows')/'Confluence.exe').read_bytes(),b'exe')
    def test_tar_link_escape_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);archive=root/'test.tar.gz';dest=root/'dest';dest.mkdir()
            with tarfile.open(archive,'w:gz') as t:
                m=tarfile.TarInfo('Confluence/link');m.type=tarfile.SYMTYPE;m.linkname='../../escape';t.addfile(m)
            with self.assertRaises((ValueError,tarfile.FilterError)):extract(archive,dest,'Linux')
if __name__=='__main__':unittest.main()
