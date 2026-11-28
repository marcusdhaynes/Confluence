"""Build and validate platform-native portable Confluence preview packages."""
import argparse
import hashlib
import json
import os
import pathlib
import platform
import plistlib
import shutil
import subprocess
import sys
import tarfile
import zipfile

ROOT=pathlib.Path(__file__).resolve().parent.parent
DIST=ROOT/'dist'
OUT=ROOT/'release-out'
VERSION='0.1.0-alpha'

def run(*args,**kwargs):
    subprocess.run([str(a) for a in args],check=True,**kwargs)

def arch():
    value=platform.machine().lower()
    if value in ('amd64','x86_64'):return 'x64'
    if value in ('arm64','aarch64'):return 'arm64'
    raise RuntimeError('Unsupported build architecture: '+value)

def write_text(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(text,encoding='utf-8')

def archive_tar(source,target):
    with tarfile.open(target,'w:gz',dereference=False) as tf:tf.add(source,arcname=source.name)

def archive_zip(source,target):
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for path in sorted(source.rglob('*')):
            if path.is_file():z.write(path,path.relative_to(source.parent))

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--expected-arch',choices=['x64','arm64'],required=True)
    p.add_argument('--installer',action='store_true')
    a=p.parse_args();system=platform.system();machine=arch()
    if machine!=a.expected_arch:raise RuntimeError('Unexpected runner architecture: '+machine)
    if system not in ('Windows','Linux','Darwin'):raise RuntimeError('Unsupported platform')
    if OUT.exists():raise RuntimeError('release-out must be new; refusing to overwrite')
    OUT.mkdir()
    run('cargo','build','--release','--manifest-path',ROOT/'native'/'Cargo.toml',timeout=900)
    mode=['--windowed','--osx-bundle-identifier','com.somniel.confluence.preview'] if system=='Darwin' else ['--console']
    run(sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir',*mode,
        '--name','Confluence','--distpath',DIST,'--workpath',ROOT/'build'/'freeze',
        '--specpath',ROOT/'build',ROOT/'native'/'desktop.py',timeout=900)
    bundle=DIST/'Confluence';suffix='.exe' if system=='Windows' else ''
    if system=='Darwin':bundle=DIST/'Confluence.app'/'Contents'/'MacOS'
    native='confluence-native-probe'+suffix
    shutil.copy2(ROOT/'native'/'target'/'release'/native,bundle/native)
    metadata=bundle.parent/'Resources' if system=='Darwin' else bundle
    metadata.mkdir(parents=True,exist_ok=True)
    shutil.copy2(ROOT/'distbuild'/'PREVIEW.txt',metadata/'README.txt')
    write_text(metadata/'VERSION',VERSION+'\n')
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    write_text(metadata/'BUILD.json',json.dumps({'tag':'preview-'+commit[:12],'commit':commit,'version':VERSION})+'\n')
    if system=='Darwin':
        run('codesign','--force','--sign','-',bundle/native,timeout=90)
        run('codesign','--force','--deep','--sign','-',DIST/'Confluence.app',timeout=90)
        run('codesign','--verify','--deep','--strict',DIST/'Confluence.app',timeout=90)
    # Test the actual frozen app, not the source interpreter.
    run(bundle/('Confluence'+suffix),'--self-test',timeout=100,cwd=bundle)
    tag={'Windows':'windows','Linux':'linux','Darwin':'macos'}[system]+'-'+machine
    base='Confluence-'+VERSION+'-'+tag
    if system=='Windows':
        archive_zip(bundle,OUT/(base+'-portable.zip'))
        if a.installer:
            candidates=[shutil.which('iscc'),str(pathlib.Path(os.environ.get('ProgramFiles(x86)','C:/Program Files (x86)'))/'Inno Setup 6'/'ISCC.exe')]
            iscc=next((x for x in candidates if x and pathlib.Path(x).is_file()),None)
            if not iscc:raise RuntimeError('Inno Setup 6 is required for the Windows installer')
            run(iscc,'/DBundleDir='+str(bundle),'/DOutputDir='+str(OUT),
                '/DOutputName='+base+'-setup',ROOT/'distbuild'/'windows.iss',timeout=300)
    elif system=='Linux':
        if machine=='x64':
            shutil.copy2(ROOT/'distbuild'/'steam-deck-install.py',bundle/'steam-deck-install.py')
            shutil.copy2(ROOT/'distbuild'/'STEAM-DECK.txt',bundle/'STEAM-DECK.txt')
            run(bundle/'Confluence','--handheld-self-test',timeout=45,cwd=bundle)
        else:
            shutil.copy2(ROOT/'distbuild'/'RASPBERRY-PI.txt',bundle/'RASPBERRY-PI.txt')
            run(bundle/'Confluence','--pi-self-test',timeout=45,cwd=bundle)
        archive_tar(bundle,OUT/(base+'-portable.tar.gz'))
        if a.installer:
            stage=ROOT/'build'/'deb-root'
            if stage.exists():shutil.rmtree(stage)
            shutil.copytree(bundle,stage/'opt'/'confluence',symlinks=True)
            write_text(stage/'DEBIAN'/'control','Package: confluence-preview\nVersion: 0.1.0~alpha\nSection: net\nPriority: optional\nArchitecture: '+('amd64' if machine=='x64' else 'arm64')+'\nMaintainer: Confluence project\nDepends: ffmpeg, libopus0\nRecommends: mpv\nDescription: Experimental encrypted remote desktop client\n')
            write_text(stage/'usr'/'bin'/'confluence','#!/bin/sh\nexec /opt/confluence/Confluence "$@"\n')
            (stage/'usr'/'bin'/'confluence').chmod(0o755)
            write_text(stage/'usr'/'share'/'applications'/'confluence-preview.desktop','[Desktop Entry]\nType=Application\nName=Confluence Preview\nExec=confluence\nTerminal=false\nCategories=Network;RemoteAccess;\n')
            run('dpkg-deb','--root-owner-group','--build',stage,OUT/(base+'.deb'),timeout=180)
            run('dpkg-deb','--info',OUT/(base+'.deb'))
    else:
        stage=ROOT/'build'/'macos-stage';stage.mkdir(parents=True,exist_ok=True)
        app=stage/'Confluence.app'
        shutil.copytree(DIST/'Confluence.app',app,symlinks=True)
        mac=app/'Contents'/'MacOS'
        run(mac/'Confluence','--self-test',timeout=100,cwd=mac)
        run('codesign','--verify','--deep','--strict',app,timeout=90)
        archive_tar(app,OUT/(base+'-portable.tar.gz'))
        if a.installer:
            os.symlink('/Applications',stage/'Applications')
            run('hdiutil','create','-volname','Confluence Preview','-srcfolder',stage,'-format','UDZO',OUT/(base+'.dmg'),timeout=300)
            run('hdiutil','verify',OUT/(base+'.dmg'),timeout=180)
    for path in sorted(OUT.iterdir()):
        if path.is_file():print(sha(path),path.name)
if __name__=='__main__':main()
