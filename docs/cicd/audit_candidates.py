"""Compare existing Rust lock candidates and audit public registry versions via OSV.
No dependency installation, lockfile changes, credentials or source code transmission.
"""
import argparse
import hashlib
import json
import pathlib
import random
import time
import tomllib
import urllib.error
import urllib.request

LOCKS = ('Cargo.lock', 'native/Cargo.lock', 'mobile/native/Cargo.lock',
         'ios/native/Cargo.lock', 'native-access-extension/host/src-tauri/Cargo.lock')


def inventory(root):
    found = {str(p.relative_to(root)) for p in root.rglob('Cargo.lock')}
    if found != set(LOCKS):
        raise ValueError('Unexpected lockfile inventory')
    digests, packages, unsupported = {}, set(), set()
    for name in LOCKS:
        data = (root / name).read_bytes()
        digests[name] = hashlib.sha256(data).hexdigest()
        for p in tomllib.loads(data.decode())['package']:
            source = p.get('source', '')
            if source == 'registry+https://github.com/rust-lang/crates.io-index':
                packages.add((p['name'], p['version']))
            elif source:
                unsupported.add((p['name'], p['version']))
    if not packages:
        raise ValueError('Empty public registry package inventory')
    return digests, packages, unsupported


def request_batch(queries):
    body = json.dumps({'queries': queries}).encode()
    request = urllib.request.Request('https://api.osv.dev/v1/querybatch', data=body,
                                     headers={'Content-Type': 'application/json'}, method='POST')
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                return json.load(response)['results']
        except urllib.error.HTTPError as exc:
            if exc.code not in (408, 429, 500, 502, 503, 504) or attempt == 3:
                raise
            print(f'OSV transient HTTP {exc.code}, attempt {attempt + 1}', flush=True)
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
            print(f'OSV transient transport failure, attempt {attempt + 1}', flush=True)
        time.sleep(2 ** attempt + random.random())


def scan(packages, query=request_batch):
    findings = []
    packages = sorted(packages)
    for offset in range(0, len(packages), 50):
        pending = [{'package': {'name': n, 'ecosystem': 'crates.io'}, 'version': v}
                   for n, v in packages[offset:offset + 50]]
        for _ in range(20):
            if not pending:
                break
            results = query(pending)
            if len(results) != len(pending):
                raise ValueError('Incomplete OSV response')
            next_batch = []
            for q, r in zip(pending, results):
                if not isinstance(r, dict):
                    raise ValueError('Invalid OSV result')
                for vuln in r.get('vulns', []):
                    findings.append({'name': q['package']['name'], 'version': q['version'],
                                     'advisory': vuln['id']})
                if r.get('next_page_token'):
                    next_batch.append({**q, 'page_token': r['next_page_token']})
            pending = next_batch
        if pending:
            raise ValueError('OSV pagination limit exceeded')
    return findings



def transport_self_test():
    # Exercise the real request/retry code with deterministic local fixtures.
    # No DNS, HTTP, credentials, or real sleep is used.
    import io
    import socket
    from unittest.mock import patch
    queries = [{'package': {'name': 'fixture', 'ecosystem': 'crates.io'}, 'version': '1'}]

    def http(code):
        return urllib.error.HTTPError('https://api.osv.dev/v1/querybatch', code, 'fixture', {}, None)

    scenarios = [
        ('success', [], None),
        ('rate-limit', [http(429)], None),
        ('service-unavailable', [http(503), http(502)], None),
        ('dns', [urllib.error.URLError(socket.gaierror(-3, 'fixture DNS'))], None),
        ('timeout', [TimeoutError('fixture timeout')], None),
        ('permanent-404', [http(404)], urllib.error.HTTPError),
        ('permanent-403', [http(403)], urllib.error.HTTPError),
        ('exhausted-503', [http(503) for _ in range(4)], urllib.error.HTTPError),
        ('exhausted-transport', [urllib.error.URLError('fixture') for _ in range(4)], urllib.error.URLError),
    ]
    for name, errors, expected in scenarios:
        with patch('urllib.request.urlopen', side_effect=errors+[io.BytesIO(b'{"results":[{}]}')]) as request, patch('time.sleep') as sleep, patch('random.random', return_value=0.25):
            try:
                result = request_batch(queries)
                assert expected is None and result == [{}], name
            except (urllib.error.HTTPError, urllib.error.URLError) as exc:
                assert expected is not None and isinstance(exc, expected), name
            calls = len(errors) + (expected is None)
            assert request.call_count == calls, name
            assert [c.args[0] for c in sleep.call_args_list] == [2**i+0.25 for i in range(calls-1)], name
            for call in request.call_args_list:
                req = call.args[0]
                assert req.full_url == 'https://api.osv.dev/v1/querybatch' and req.get_method() == 'POST'
                assert json.loads(req.data) == {'queries': queries} and call.kwargs['timeout'] == 25
            print('PASS advisory transport', name, 'attempts', calls, flush=True)

def self_test():
    transport_self_test()
    calls = []
    def fake(queries):
        calls.append(queries)
        if len(calls) == 1:
            return [{'vulns': [{'id': 'TEST-1'}], 'next_page_token': 'next'}, {}]
        assert queries[0]['page_token'] == 'next'
        return [{'vulns': [{'id': 'TEST-2'}]}]
    assert [x['advisory'] for x in scan({('a', '1'), ('b', '2')}, fake)] == ['TEST-1', 'TEST-2']
    try:
        scan({('a', '1')}, lambda q: [])
    except ValueError:
        pass
    else:
        raise AssertionError('Incomplete response accepted')
    print('PASS: batched queries, pagination, advisory retention and incomplete-response rejection')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('first', nargs='?', type=pathlib.Path)
    parser.add_argument('second', nargs='?', type=pathlib.Path)
    parser.add_argument('output', nargs='?', type=pathlib.Path)
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.first and args.second and args.output:
        report = {'scope': 'Rust public crates.io candidate versions only; not a deployed SBOM',
                  'complete': False}
        try:
            a, ap, au = inventory(args.first)
            b, bp, bu = inventory(args.second)
            report.update({'first_lock_hashes': a, 'second_lock_hashes': b,
                           'identical_lockfiles': a == b,
                           'added_versions': sorted(bp - ap), 'removed_versions': sorted(ap - bp),
                           'unsupported_sources': sorted(au | bu), 'queried_versions': len(ap | bp)})
            report['findings'] = scan(ap | bp)
            report['complete'] = True
        finally:
            args.output.write_text(json.dumps(report, indent=2) + '\n')
            print(json.dumps(report, indent=2))
        if not report['identical_lockfiles'] or report['unsupported_sources'] or report['findings']:
            raise SystemExit('Dependency drift, unscanned sources or advisories require review')
    else:
        parser.error('supply two candidate folders and report path or --self-test')
