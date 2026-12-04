"""Exercise checked-in CI routing and Pages preflight in a disposable sandbox.
No network, GitHub credentials, publication, or application modifications.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / '.github/workflows'


def heredoc(path):
    text = path.read_text()
    body = text.split("          python3 - <<'PY'\n", 1)[1].split("\n          PY", 1)[0]
    return textwrap.dedent(body)


def routing():
    source = heredoc(WORKFLOWS / 'ci.yml')
    # Execute the actual classifier against real git diffs in a new repository.
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        def git(*args):
            return subprocess.check_output(['git', '-C', folder, *args], text=True).strip()
        git('init', '-q')
        git('config', 'user.email', 'ci-fixture@example.invalid')
        git('config', 'user.name', 'CI fixture')
        git('commit', '--allow-empty', '-qm', 'baseline')
        base = git('rev-parse', 'HEAD')
        scenarios = [
            (['web/app.mjs'], 'false'),
            (['docs/CICD_COMPLETION.md'], 'false'),
            (['.github/workflows/followup-evidence.yml'], 'false'),
            (['web/index.html', 'docs/cicd/regression.py'], 'false'),
            (['web/index.html', 'engine/lib.rs'], 'true'),
            (['native/Cargo.toml'], 'true'),
            (['.github/workflows/ci.yml'], 'true'),
            (['unknown.txt'], 'true'),
        ]
        for paths, expected in scenarios:
            git('reset', '--hard', base)
            for name in paths:
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('fixture')
            git('add', '.')
            git('commit', '-qm', 'fixture')
            output = root / '.output'
            output.unlink(missing_ok=True)
            env = dict(os.environ, BASE=base, EVENT='push', GITHUB_OUTPUT=str(output))
            subprocess.run([sys.executable, '-c', source], cwd=root, env=env, check=True, timeout=10)
            assert output.read_text().strip() == 'native='+expected, paths
            output.unlink()
            print('PASS routing', paths, expected)
        for event, revision in [('workflow_dispatch', base), ('push', '0'*40), ('push', 'f'*40)]:
            output = root / '.output'
            output.unlink(missing_ok=True)
            subprocess.run([sys.executable, '-c', source], cwd=root,
                           env=dict(os.environ, BASE=revision, EVENT=event, GITHUB_OUTPUT=str(output)),
                           check=True, timeout=10, stderr=subprocess.DEVNULL)
            assert output.read_text().strip() == 'native=true'
            output.unlink()
            print('PASS conservative fallback', event, revision[:8])
    for filename in ('ci.yml','native.yml','media.yml','remote-session.yml'):
        text = (WORKFLOWS / filename).read_text().split('\njobs:', 1)[0]
        for audit in ('infrastructure-qualification.yml','evidence-audit.yml','followup-evidence.yml'):
            assert text.count('.github/workflows/'+audit) == 2, filename
        assert 'workflow_dispatch:' in text
    print('PASS narrow audit-only trigger exclusions')


def pages():
    text = (WORKFLOWS / 'pages.yml').read_text()
    section = text.split('      - name: Verify artifact discovery and publication ordering\n', 1)[1]
    body = textwrap.dedent(section.split('        run: |\n', 1)[1].split('\n      - name: Deploy', 1)[0])
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        # Use the exact guard, substituting only its temporary file path.
        body = body.replace('/tmp/pages-artifact-id', str(root/'artifact-id'))
        gh = root / 'gh'
        gh.write_text("""#!/bin/sh
case "$2" in
  */artifacts)
    n=0
    if [ -f "$STATE" ]; then n=$(cat "$STATE"); fi
    n=$((n+1))
    printf '%s' "$n" > "$STATE"
    case "$SCENARIO" in
      delayed) [ "$n" -ge 3 ] && echo 42 || true ;;
      missing) : ;;
      outage) exit 1 ;;
      *) echo 42 ;;
    esac ;;
  */git/trees/main)
    case "$SCENARIO" in
      stale) echo different ;;
      tree-outage) exit 1 ;;
      empty-tree) : ;;
      *) echo expected ;;
    esac ;;
  *) exit 91 ;;
esac
""")
        sleep = root/'sleep'
        sleep.write_text('#!/bin/sh\nexit 0\n')
        for p in (gh,sleep):
            p.chmod(0o755)
        for scenario, code, value, calls in [
            ('ready',0,'true',1),('delayed',0,'true',3),
            ('stale',0,'false',1),('missing',1,None,6),
            ('outage',1,None,6),('tree-outage',1,None,1),
            ('empty-tree',1,None,1)]:
            output, state = root/'output', root/'state'
            for p in (output,state,root/'artifact-id'):
                p.unlink(missing_ok=True)
            env = dict(os.environ, PATH=folder+os.pathsep+os.environ['PATH'],
                       SCENARIO=scenario, STATE=str(state), GITHUB_OUTPUT=str(output),
                       GITHUB_REPOSITORY='fixture/repo', GITHUB_RUN_ID='123', EXPECTED_TREE='expected')
            env.pop('GH_TOKEN',None)
            result = subprocess.run(['bash','-c',body],env=env,cwd=root,capture_output=True,text=True,timeout=10)
            assert (result.returncode==0)==(code==0), (scenario,result.stderr,result.stdout)
            assert int(state.read_text())==calls, scenario
            if value is None:
                assert not output.exists() or 'publish=true' not in output.read_text(), scenario
            else:
                assert output.read_text().strip()=='publish='+value, scenario
            print('PASS Pages preflight',scenario,'attempts',calls)
    print('PASS all failure scenarios; no actual deployment exercised')


if __name__ == '__main__':
    routing()
    pages()
