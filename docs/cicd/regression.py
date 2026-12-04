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



def ordering_and_timeouts():
    """Exercise actual Pages preflight across an isolated queued publication sequence.
    The lock models the configured workflow-wide concurrency; it is not GitHub itself.
    Never invoke the deployment action or a real GitHub API.
    """
    import concurrent.futures
    import fcntl
    import re
    import threading
    import time
    text = (WORKFLOWS / 'pages.yml').read_text()
    assert re.search(r'(?m)^concurrency:\s*\n  group: confluence-pages\n  cancel-in-progress: false$', text)
    assert "if: steps.ready.outputs.publish == 'true'" in text
    section = text.split('      - name: Verify artifact discovery and publication ordering\n', 1)[1]
    body = textwrap.dedent(section.split('        run: |\n', 1)[1].split('\n      - name: Deploy', 1)[0])
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        current, published = root/'current', root/'published'
        current.write_text('old')
        gh = root/'gh'
        gh.write_text("""#!/bin/sh
case "$2" in
  */artifacts) echo 42 ;;
  */git/trees/main) cat "$CURRENT" ;;
  *) exit 91 ;;
esac
""")
        gh.chmod(0o755)
        ready, allow_finish = threading.Event(), threading.Event()
        env0=dict(os.environ, PATH=folder+os.pathsep+os.environ['PATH'],
                  CURRENT=str(current), GITHUB_REPOSITORY='fixture/repo')
        env0.pop('GH_TOKEN',None)
        def attempt(revision, number, hold=False):
            with (root/'lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                out=root/f'output-{number}'
                script=body.replace('/tmp/pages-artifact-id',str(root/f'artifact-{number}'))
                env=dict(env0,GITHUB_RUN_ID=str(number),EXPECTED_TREE=revision,GITHUB_OUTPUT=str(out))
                subprocess.run(['bash','-c',script],env=env,cwd=root,check=True,timeout=10)
                decision=out.read_text().strip()
                if hold:
                    ready.set()
                    assert allow_finish.wait(10),'fixture release timeout'
                if decision=='publish=true':
                    with published.open('a') as log: log.write(revision+'\n')
                return decision
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            old=pool.submit(attempt,'old',1,True)
            assert ready.wait(10)
            current.write_text('new')
            newer=pool.submit(attempt,'new',2)
            # A later source revision arrives while an older publication holds the lock.
            # The older active transaction completes; the newer cannot overwrite it mid-flight.
            assert not newer.done()
            allow_finish.set()
            assert old.result(timeout=15)=='publish=true'
            assert newer.result(timeout=15)=='publish=true'
        assert attempt('old',3)=='publish=false'
        assert published.read_text().splitlines()==['old','new']
        print('PASS serialized active publication, queued new revision, late stale rejection')
        assert attempt('new',4)=='publish=true'  # same source may be requalified
        print('PASS same-source requalification')
        # Execute actual guard with a hanging API subprocess under the same bounded
        # process mechanism used by hosted step/job deadlines; no live deployment.
        gh.write_text('#!/bin/sh\nsleep 60\n')
        env=dict(env0,GITHUB_RUN_ID='5',EXPECTED_TREE='new',GITHUB_OUTPUT=str(root/'timed-output'))
        script=body.replace('/tmp/pages-artifact-id',str(root/'timed-artifact'))
        result=subprocess.run(['timeout','--kill-after=1','0.2','bash','-c',script],
                              env=env,cwd=root,capture_output=True,text=True,timeout=4)
        assert result.returncode==124, result
        assert not (root/'timed-output').exists()
        print('PASS timed-out artifact API fails closed before publication')
    # All current job limits, including audit jobs, are explicit. Parse workflow
    # job boundaries by indentation, not text occurrence counts.
    total=0
    for path in sorted(WORKFLOWS.glob('*.yml')):
        jobs=path.read_text().split('\njobs:\n',1)[1]
        blocks=re.split(r'(?m)^  ([\w-]+):\s*\n',jobs)
        assert len(blocks)>1,path
        for name, block in zip(blocks[1::2],blocks[2::2]):
            m=re.search(r'(?m)^    timeout-minutes: (\d+)\s*$',block)
            assert m and 1<=int(m.group(1))<=60,(path.name,name)
            total+=1
    print('PASS explicit bounded job timeouts',total)

if __name__ == '__main__':
    routing()
    pages()
    ordering_and_timeouts()
