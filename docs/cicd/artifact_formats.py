"""Inspect retained qualified packages without executing or installing them.
Portable payload identity, binary headers, Debian control metadata, mobile
bundle metadata and checksums are separate from installer execution/signing.
"""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import re
import struct
import subprocess
import tarfile
import tempfile
import zipfile
from package_provenance import PREFIX, inventory

VERSION = '0.1.0-alpha'
TARGETS = ('windows-x64','linux-x64','macos-x64','macos-arm64','linux-arm64')


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def proof_files(root, proof, source, run, names):
    p = json.loads(proof.read_text())
    assert p['source_sha'] == source and str(p['run_id']) == str(run)
    entries = {x['name']:x for x in p['packages']}
    assert len(entries)==len(p['packages'])
    assert set(names) <= set(entries)
    for name in names:
        path=root/name
        assert path.is_file() and not path.is_symlink()
        assert path.stat().st_size==entries[name]['bytes']>0
        assert digest(path)==entries[name]['sha256']
    return p


def binary(data, target, installer=False):
    if target.startswith('windows'):
        assert data[:2]==b'MZ' and len(data)>=64
        off=struct.unpack_from('<I',data,60)[0]
        assert data[off:off+4]==b'PE\0\0'
        machine=struct.unpack_from('<H',data,off+4)[0]
        assert machine in ((0x14c,0x8664) if installer else (0x8664,))
        return hex(machine)
    if target.startswith('linux'):
        assert data[:5]==b'\x7fELF\x02' and data[5]==1
        machine=struct.unpack_from('<H',data,18)[0]
        assert machine==(183 if target.endswith('arm64') else 62)
        return str(machine)
    assert data[:4]==b'\xcf\xfa\xed\xfe'
    cpu=struct.unpack_from('<I',data,4)[0]
    assert cpu==(0x0100000c if target.endswith('arm64') else 0x01000007)
    return hex(cpu)


def inspect_members(archive, target, source):
    mac=target.startswith('macos')
    windows=target.startswith('windows')
    root='Confluence.app/Contents/' if mac else 'Confluence/'
    metadata=root+('Resources/' if mac else '')
    exe=root+('MacOS/' if mac else '')+'Confluence'+('.exe' if windows else '')
    native=root+('MacOS/' if mac else '')+'confluence-native-probe'+('.exe' if windows else '')
    wanted={metadata+'BUILD.json',metadata+'VERSION',exe,native}
    contents={}
    if windows:
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            for name in wanted:
                assert z.namelist().count(name)==1
                with z.open(name) as f: contents[name]=f.read(65536)
    else:
        with tarfile.open(archive,'r:gz') as tar:
            for member in tar:
                if member.name in wanted:
                    assert member.isfile() and member.name not in contents
                    with tar.extractfile(member) as f: contents[member.name]=f.read(65536)
    assert set(contents)==wanted, (archive.name, set(contents))
    assert json.loads(contents[metadata+'BUILD.json'])=={'tag':'preview-'+source[:12],'commit':source,'version':VERSION}
    assert contents[metadata+'VERSION'].decode().strip()==VERSION
    print('PASS portable metadata and binary architectures',archive.name,source,VERSION,binary(contents[exe],target),binary(contents[native],target))


def inspect_desktop(root,proof,target,source,run,portable_only=False):
    suffix='zip' if target.startswith('windows') else 'tar.gz'
    stem=PREFIX+target
    portable=stem+'-portable.'+suffix
    installer=stem+('-setup.exe' if target.startswith('windows') else '.dmg' if target.startswith('macos') else '.deb')
    names=[portable] if portable_only else [portable,installer]
    p=proof_files(root,proof,source,run,names)
    assert p['target']==target
    assert {x['name'] for x in p['packages']}=={portable,installer}
    if not portable_only:
        allowed=set(names) | ({'SHA256SUMS.txt'} if target=='linux-arm64' else set())
        assert {x.name for x in root.iterdir()}==allowed
        if target!='linux-arm64': assert inventory(root,target)==p['packages']
    inspect_members(root/portable,target,source)
    if portable_only: return
    path=root/installer
    if target.startswith('windows'):
        with path.open('rb') as f: print('PASS installer PE header',path.name,binary(f.read(65536),target,True))
    elif target.startswith('macos'):
        with path.open('rb') as f:
            f.seek(-512,2)
            assert f.read(4)==b'koly'
        print('PASS DMG UDIF footer',path.name)
    else:
        for field,expected in [('Package','confluence-preview'),('Version','0.1.0~alpha'),('Architecture','arm64' if target.endswith('arm64') else 'amd64')]:
            actual=subprocess.check_output(['dpkg-deb','-f',str(path),field],text=True,timeout=20).strip()
            assert actual==expected,(field,actual,expected)
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(['dpkg-deb','--extract',str(path),folder],check=True,timeout=120)
            app=Path(folder)/'opt/confluence'
            assert json.loads((app/'BUILD.json').read_text())=={'tag':'preview-'+source[:12],'commit':source,'version':VERSION}
            assert (app/'VERSION').read_text().strip()==VERSION
            for name in ['Confluence','confluence-native-probe']:
                with (app/name).open('rb') as f: binary(f.read(65536),target)
        print('PASS Debian control and installed payload metadata',path.name)


def inspect_ios(root,proof,source,run):
    names=['Confluence-iOS-unsigned.zip','Confluence-iOS-simulator.zip']
    p=proof_files(root,proof,source,run,names)
    assert {x['name'] for x in p['packages']}==set(names)
    for name in names:
        with zipfile.ZipFile(root/name) as z:
            assert z.testzip() is None
            for bundle,identifier,executable in [('Confluence.app','com.somniel.confluence.ios','Confluence'),('Confluence.app/PlugIns/ConfluenceBroadcast.appex','com.somniel.confluence.ios.broadcast','ConfluenceBroadcast')]:
                meta=plistlib.loads(z.read(bundle+'/Info.plist'))
                assert meta['CFBundleIdentifier']==identifier
                assert meta['CFBundleExecutable']==executable
                # Observed generated version of these exact retained previews,
                # not a new project marketing-version setting.
                assert meta['CFBundleShortVersionString']=='1.0'
                assert meta['CFBundleVersion']=='1'
                assert meta['MinimumOSVersion']=='16.0'
                expected_platform='iPhoneSimulator' if name.endswith('-simulator.zip') else 'iPhoneOS'
                assert meta['CFBundleSupportedPlatforms']==[expected_platform]
                with z.open(bundle+'/'+executable) as f: binary(f.read(65536),'macos-arm64')
                if 'broadcast' in identifier:
                    assert meta['NSExtension']['NSExtensionPointIdentifier']=='com.apple.broadcast-services-upload'
                print('PASS iOS bundle identity and arm64 header',name,identifier,json.dumps({k:meta.get(k) for k in ('CFBundleShortVersionString','CFBundleVersion','MinimumOSVersion','CFBundleSupportedPlatforms')}))
    print('iOS project does not explicitly declare marketing/build version; record actual values, do not invent an expected version.')


def inspect_android(root,proof,source,run,aapt):
    names=['app-debug.apk']
    p=proof_files(root,proof,source,run,names)
    assert {x['name'] for x in p['packages']}==set(names)
    path=root/names[0]
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None and {'AndroidManifest.xml','classes.dex'} <= set(z.namelist())
        for abi in ['arm64-v8a','x86_64']:
            files=[n for n in z.namelist() if n.startswith('lib/'+abi+'/') and n.endswith('.so')]
            assert files
            for name in files:
                with z.open(name) as f: binary(f.read(65536),'linux-arm64' if abi=='arm64-v8a' else 'linux-x64')
    info=subprocess.check_output([aapt,'dump','badging',str(path)],text=True,timeout=30)
    line=next(x for x in info.splitlines() if x.startswith('package:'))
    assert re.search(r"\bname='com\.somniel\.confluence'",line)
    assert "versionCode='1'" in line and "versionName='0.1.0-alpha'" in line
    assert "sdkVersion:'26'" in info and "targetSdkVersion:'35'" in info
    print('PASS APK identity, version, SDK and native architectures',line)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('target',choices=(*TARGETS,'ios','android'))
    p.add_argument('root',type=Path)
    p.add_argument('proof',type=Path)
    p.add_argument('source')
    p.add_argument('run')
    p.add_argument('--portable-only',action='store_true')
    p.add_argument('--aapt')
    a=p.parse_args()
    if a.target=='ios': inspect_ios(a.root,a.proof,a.source,a.run)
    elif a.target=='android': inspect_android(a.root,a.proof,a.source,a.run,a.aapt)
    else: inspect_desktop(a.root,a.proof,a.target,a.source,a.run,a.portable_only)
