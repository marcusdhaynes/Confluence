"""Explicitly authorized side-by-side preview updates, never overwrite a running app.

SHA-256 from the official HTTPS GitHub release protects integrity, not independent
publisher authentication. Preview downloads require explicit user approval.
"""
import datetime
import hashlib
import json
import os
import pathlib
import platform
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import urllib.request
import urllib.parse
import zipfile

REPO='marcusdhaynes/Confluence'
API='https://api.github.com/repos/'+REPO+'/releases?per_page=30'
TAG=re.compile(r'^preview-[0-9a-f]{12}$')
MAX_ARCHIVE=350*1024*1024
MAX_UNPACKED=1024*1024*1024
MAX_FILES=20000

def platform_tag(system=None,machine=None):
    system=system or platform.system();machine=(machine or platform.machine()).lower()
    arch={'amd64':'x64','x86_64':'x64','arm64':'arm64','aarch64':'arm64'}.get(machine)
    osname={'Windows':'windows','Linux':'linux','Darwin':'macos'}.get(system)
    if not arch or not osname:raise ValueError('Unsupported update platform')
    return osname+'-'+arch, '.zip' if system=='Windows' else '.tar.gz'

def read_build(app_dir):
    directory=pathlib.Path(app_dir)
    p=directory/'BUILD.json'
    if not p.exists() and directory.name=='MacOS' and directory.parent.name=='Contents':p=directory.parent/'Resources'/'BUILD.json'
    if not p.is_file() or p.stat().st_size>4096:raise ValueError('Updates require a packaged preview build.')
    data=json.loads(p.read_text(encoding='utf-8'))
    if not TAG.fullmatch(data.get('tag','')) or not re.fullmatch('[0-9a-f]{40}',data.get('commit','')) or data['tag']!='preview-'+data['commit'][:12]:
        raise ValueError('Invalid current build identity.')
    return data

def allowed_url(url):
    p=urllib.parse.urlsplit(url)
    return p.scheme=='https' and p.username is None and p.password is None and p.port in (None,443) and p.hostname in ('api.github.com','github.com','release-assets.githubusercontent.com','objects.githubusercontent.com')

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed_url(newurl):raise ValueError('Untrusted download redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(url,limit,target=None):
    if not allowed_url(url):raise ValueError('Untrusted download URL')
    opener=urllib.request.build_opener(SafeRedirect())
    req=urllib.request.Request(url,headers={'User-Agent':'Confluence-preview-updater','Accept':'application/octet-stream'})
    with opener.open(req,timeout=20) as response:
        if not allowed_url(response.geturl()):raise ValueError('Untrusted final URL')
        length=response.headers.get('Content-Length')
        if length and int(length)>limit:raise ValueError('Download exceeds size limit')
        digest=hashlib.sha256();size=0;data=bytearray()
        while True:
            part=response.read(65536)
            if not part:break
            size+=len(part)
            if size>limit:raise ValueError('Download exceeds size limit')
            digest.update(part)
            if target is None:data.extend(part)
            else:target.write(part)
        return bytes(data) if target is None else (size,digest.hexdigest())

def asset_url(tag,asset):
    name=asset['name']
    if not re.fullmatch(r'[A-Za-z0-9._-]+',name):raise ValueError('Invalid asset name')
    expected='https://github.com/'+REPO+'/releases/download/'+tag+'/'+name
    if asset.get('browser_download_url')!=expected:raise ValueError('Asset is not from the official release')
    return expected

def select_release(rows,current,system=None,machine=None):
    if not isinstance(rows,list):raise ValueError('Invalid release response')
    plat,ext=platform_tag(system,machine)
    eligible=[r for r in rows if not r.get('draft') and r.get('prerelease') and TAG.fullmatch(r.get('tag_name','')) and r.get('published_at')]
    old=next((r for r in eligible if r['tag_name']==current),None)
    if old is None:raise ValueError('Current build is not in the recent published preview history; use the release page.')
    def stamp(r):return datetime.datetime.fromisoformat(r['published_at'].replace('Z','+00:00'))
    for r in sorted(eligible,key=stamp,reverse=True):
        if stamp(r)<=stamp(old):continue
        tag=r['tag_name']
        assets=r.get('assets',[])
        package=[a for a in assets if re.fullmatch(r'Confluence-[A-Za-z0-9.-]+-'+re.escape(plat)+'-portable'+re.escape(ext),a.get('name',''))]
        sums=[a for a in assets if a.get('name')=='SHA256SUMS.txt']
        if len(package)!=1 or len(sums)!=1:continue
        a=package[0]
        if not isinstance(a.get('size'),int) or not 0<a['size']<=MAX_ARCHIVE:continue
        return {'tag':tag,'name':a['name'],'size':a['size'],'url':asset_url(tag,a),'sums':asset_url(tag,sums[0])}
    return None

def check(app_dir):
    current=read_build(app_dir)['tag']
    return select_release(json.loads(fetch(API,4*1024*1024)),current)

def checksum(raw,name):
    matches=[]
    for line in raw.decode('ascii').splitlines():
        m=re.fullmatch(r'([a-f0-9]{64}) [ *]([A-Za-z0-9._-]+)',line)
        if m and m[2]==name:matches.append(m[1])
    if len(matches)!=1:raise ValueError('Missing or ambiguous package checksum')
    return matches[0]

def safe_name(name,root):
    # Windows path aliases and special filenames are rejected on all platforms.
    parts=name.rstrip('/').split('/')
    if not parts or parts[0]!=root or any(not p or p in ('.','..') or p.endswith((' ','.')) or re.search(r'[\\:\x00]',p) for p in parts):
        raise ValueError('Unsafe archive path: '+name[:120])
    if any(p.split('.')[0].upper() in ('CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]) for p in parts):
        raise ValueError('Reserved archive path')
    return '/'.join(parts)

def extract(archive,dest,system=None):
    system=system or platform.system();root='Confluence.app' if system=='Darwin' else 'Confluence'
    names=set();total=0;count=0
    def admit(name,size):
        nonlocal total,count
        name=safe_name(name,root);key=name.casefold()
        if key in names:raise ValueError('Duplicate archive path')
        names.add(key);count+=1;total+=size
        if total>MAX_UNPACKED or count>MAX_FILES:raise ValueError('Archive exceeds unpacking limits')
    if system=='Windows':
        with zipfile.ZipFile(archive) as z:
            for m in z.infolist():
                # Inspect the original ZIP name before platform-specific normalization.
                admit(m.orig_filename,m.file_size)
                if m.filename!=m.orig_filename:raise ValueError('Normalized ZIP member name is not permitted')
                mode=(m.external_attr>>16)&0xffff
                if stat.S_ISLNK(mode):raise ValueError('ZIP symbolic link not permitted')
            z.extractall(dest)
    else:
        with tarfile.open(archive,'r:gz') as t:
            members=[]
            for m in t:
                admit(m.name,m.size)
                if not (m.isfile() or m.isdir() or m.issym()):raise ValueError('Unsupported archive member')
                tarfile.data_filter(m,dest)
                members.append(m)
            t.extractall(dest,members=members,filter='data')
    return pathlib.Path(dest)/root

def executable(root,system=None):
    system=system or platform.system()
    return pathlib.Path(root)/('Contents/MacOS/Confluence' if system=='Darwin' else 'Confluence.exe' if system=='Windows' else 'Confluence')

def stage_release(release,parent,previous,system=None):
    system=system or platform.system()
    if not TAG.fullmatch(release['tag']):raise ValueError('Invalid preview tag')
    parent=pathlib.Path(parent).resolve();final=parent/('Confluence-'+release['tag'])
    if final.exists():raise FileExistsError('This preview is already staged. No files were overwritten.')
    expected=checksum(fetch(release['sums'],65536),release['name'])
    with tempfile.TemporaryDirectory(prefix='.confluence-stage-',dir=parent) as td:
        temp=pathlib.Path(td);archive=temp/release['name']
        with archive.open('xb') as out:size,actual=fetch(release['url'],MAX_ARCHIVE,out)
        if size!=release['size'] or actual!=expected:raise ValueError('Package checksum or size mismatch')
        staging=temp/'install';staging.mkdir()
        root=extract(archive,staging,system)
        exe=executable(root,system)
        if not exe.is_file() or read_build(exe.parent)['tag']!=release['tag']:raise ValueError('Unexpected packaged build identity')
        # The user must have approved executing an unsigned preview before calling this.
        subprocess.run([str(exe),'--self-test'],check=True,capture_output=True,timeout=100,cwd=exe.parent)
        previous=pathlib.Path(previous).resolve()
        read_build(previous.parent)
        (staging/'PREVIOUS.json').write_text(json.dumps({'executable':str(previous)})+'\n',encoding='utf-8')
        # A new directory is moved into place; the old application is never changed.
        if final.exists():raise FileExistsError('Preview directory already exists')
        staging.rename(final)
    return executable(final/root.name,system)

def previous_build(app_dir):
    app=pathlib.Path(app_dir).resolve()
    roots=[app.parent,app.parent.parent.parent] if platform.system()=='Darwin' else [app.parent]
    for root in roots:
        marker=root/'PREVIOUS.json'
        if marker.is_file() and marker.stat().st_size<=4096:
            old=pathlib.Path(json.loads(marker.read_text(encoding='utf-8'))['executable'])
            if old.is_absolute() and old.is_file() and old.name in ('Confluence','Confluence.exe'):
                read_build(old.parent)
                return old
    return None
