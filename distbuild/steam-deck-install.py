#!/usr/bin/env python3
"""Create a user-local desktop shortcut for a verified extracted portable bundle.
No root, Steam config edits, downloads or automatic execution."""
import argparse,os,pathlib,stat

def quote(s):
    if any(c in s for c in ('\n','\r','\x00')):raise ValueError('Unsafe path')
    # Desktop Entry Exec field quoting; literal percent is doubled.
    return '"'+s.replace('\\','\\\\\\\\').replace('"','\\\\\"').replace('`','\\\\`').replace('$','\\\\$').replace('%','%%')+'"'

def install(bundle,home):
    bundle=bundle.resolve();binary=bundle/'Confluence'
    if not binary.is_file() or not os.access(binary,os.X_OK) or not (bundle/'confluence-native-probe').is_file():raise ValueError('Select extracted Confluence portable folder')
    folder=home/'.local/share/applications';folder.mkdir(parents=True,exist_ok=True)
    target=folder/'confluence-handheld.desktop'
    content='[Desktop Entry]\nType=Application\nName=Confluence Handheld\nExec='+quote(str(binary))+' --handheld\nTerminal=false\nCategories=Game;Network;\n'
    temp=folder/('.confluence-handheld-'+str(os.getpid())+'.tmp')
    with temp.open('x',encoding='utf-8') as out:out.write(content)
    temp.chmod(0o644);os.replace(temp,target)
    return target

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--bundle',type=pathlib.Path,default=pathlib.Path(__file__).resolve().parent);a=p.parse_args()
    print(install(a.bundle,pathlib.Path.home()))
    print('In Desktop Mode, add Confluence Handheld as a Non-Steam Game, or browse to the executable and add --handheld as launch options.')
if __name__=='__main__':main()
