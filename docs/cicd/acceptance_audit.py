"""Conservative command-preservation regression guard for the CI/CD assignment.
This is a line-level check, not a complete YAML or shell semantic analyzer.
Human review of gates, multiline commands and platform results is still required.
"""
from collections import Counter
import re
import subprocess
from pathlib import Path

BASE = 'ee6703a75245375f516bb5fc804228b55976c29e'
ROOT = Path(__file__).resolve().parents[2]
COMMAND = re.compile(r'^(?:cargo|node|python3?|timeout |xcodebuild|adb |\./|bash |ffmpeg |gradle|npm |npx |gh release|test |grep |exit |set -|trap )')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True)


def commands(source):
    result = Counter()
    for line in source.splitlines():
        line = re.sub(r'^(?:- )?run: ', '', line.strip())
        if COMMAND.match(line):
            if line.startswith(('cargo test --locked --release --manifest-path native-access-extension/host/src-tauri/Cargo.toml','cargo build --locked --release --manifest-path native-access-extension/host/src-tauri/Cargo.toml')):
                line=line.replace(' --locked', '', 1)
            line = line.replace(' --fetch-retries=3 --fetch-retry-mintimeout=1000 --fetch-retry-maxtimeout=10000 --fetch-timeout=60000', '')
            line = re.sub(r' 2>&1 \| tee ios-(?:device|simulator)-build\.log$', '', line)
            line = line.replace(' --retries 3 --timeout 30', '')
            result[line] += 1
    return result


def noninfra(revision):
    entries = {}
    for row in git('ls-tree', '-r', revision).splitlines():
        meta, path = row.split('\t', 1)
        if path.startswith(('.github/workflows/', 'docs/cicd/')) or path == 'docs/CICD_COMPLETION.md':
            continue
        entries[path] = meta
    return entries


def main():
    old_paths = [p for p in git('ls-tree', '-r', '--name-only', BASE, '.github/workflows').splitlines() if p.endswith(('.yml','.yaml'))]
    assert len(old_paths) == 18, 'Original workflow inventory changed'
    count = 0
    for p in old_paths:
        original = commands(git('show', BASE+':'+p))
        actual = commands((ROOT/p).read_text())
        missing = original - actual
        assert not missing, (p, dict(missing))
        count += sum(original.values())
        print('PASS preserved commands', p, sum(original.values()))
    for p in sorted((ROOT/'.github/workflows').glob('*.y*ml')):
        source = p.read_text()
        assert not re.search(r'^\s*continue-on-error\s*:',source,re.M), (p,'review failure bypass')
    ios=(ROOT/'.github/workflows/ios.yml').read_text()
    assert ios.count('shell: bash') >= 2
    for log in ('ios-device-build.log','ios-simulator-build.log'):
        assert re.search(r'shell: bash\n(?:[^\n]*\n){0,15}[^\n]*\| tee '+re.escape(log), ios), 'Review pipefail shell: '+log
    ci=(ROOT/'.github/workflows/infrastructure-qualification.yml').read_text()
    assert 'throw error;' in ci and 'source.replace(needle,diagnostic)' in ci
    before=noninfra(BASE)
    after=noninfra('HEAD')
    assert before==after, 'Original non-infrastructure tree changed'
    print('PASS',count,'original command occurrences; all workflow files reject continue-on-error; unchanged non-infrastructure objects',len(before))


if __name__=='__main__':
    main()
