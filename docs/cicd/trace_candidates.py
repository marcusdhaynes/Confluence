"""Trace reported Rust candidate advisories through retained Cargo.lock graphs."""
import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import tomllib

ROOTS = {
    'Cargo.lock': 'confluence-engine',
    'native/Cargo.lock': 'confluence-native-probe',
    'mobile/native/Cargo.lock': 'confluence-mobile',
    'ios/native/Cargo.lock': 'confluence-ios',
    'native-access-extension/host/src-tauri/Cargo.lock': 'confluence-host',
}


def trace(packages, root_name, affected):
    nodes = {(p['name'], p['version'], p.get('source', '')): p for p in packages}
    if len(nodes) != len(packages):
        raise ValueError('Duplicate lockfile package identity')
    roots = [k for k in nodes if k[0] == root_name and not k[2]]
    if len(roots) != 1:
        raise ValueError('Expected exactly one local root: ' + root_name)
    parent = {roots[0]: None}
    queue = deque(roots)
    while queue:
        key = queue.popleft()
        for dep in nodes[key].get('dependencies', []):
            bits = dep.split(' ', 2)
            matches = [k for k in nodes if k[0] == bits[0]
                       and (len(bits) < 2 or k[1] == bits[1])
                       and (len(bits) < 3 or '(' + k[2] + ')' == bits[2])]
            if len(matches) != 1:
                raise ValueError('Unresolved or ambiguous dependency: ' + dep)
            child = matches[0]
            if child not in parent:
                parent[child] = key
                queue.append(child)
    paths = []
    for key in sorted(parent):
        if key[:2] != affected or not key[2].startswith('registry+'):
            continue
        path = []
        while key is not None:
            path.append({'name': key[0], 'version': key[1], 'source': key[2]})
            key = parent[key]
        paths.append(list(reversed(path)))
    return paths


def report(candidate, audit):
    if not audit.get('complete') or not audit.get('identical_lockfiles'):
        raise ValueError('Prior complete, identical candidate evidence required')
    if set(audit['second_lock_hashes']) != set(ROOTS):
        raise ValueError('Unexpected lock inventory')
    graphs = {}
    for name, root in ROOTS.items():
        data = (candidate / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != audit['second_lock_hashes'][name]:
            raise ValueError('Lockfile digest mismatch: ' + name)
        graphs[name] = tomllib.loads(data.decode())['package']
    rows = []
    for finding in audit['findings']:
        affected = finding['name'], finding['version']
        paths = {name: p for name, root in ROOTS.items()
                 if (p := trace(graphs[name], root, affected))}
        rows.append({**finding, 'shortest_paths_by_lock': paths,
                     'needs_review': True})
    return {'scope': 'Candidate lockfile reachability, including potentially inactive target/dev/build dependencies; not proof of deployed exploitability or safety',
            'findings': rows}


def self_test():
    registry = 'registry+https://github.com/rust-lang/crates.io-index'
    packages = [dict(name='root', version='1', dependencies=['bridge', 'dep 2']),
                dict(name='bridge', version='1', source=registry, dependencies=['dep 1', 'bridge']),
                dict(name='dep', version='1', source=registry),
                dict(name='dep', version='2', source=registry)]
    assert [p['name'] for p in trace(packages, 'root', ('dep', '1'))[0]] == ['root', 'bridge', 'dep']
    assert len(trace(packages, 'root', ('dep', '2'))[0]) == 2
    assert not trace(packages, 'root', ('absent', '1'))
    packages[0]['dependencies'] = ['dep']
    try:
        trace(packages, 'root', ('dep', '1'))
    except ValueError:
        pass
    else:
        raise AssertionError('Ambiguous version accepted')
    print('PASS: transitive/direct paths, cycles, absent package and ambiguous version rejection')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('candidate', nargs='?', type=Path)
    parser.add_argument('audit', nargs='?', type=Path)
    parser.add_argument('output', nargs='?', type=Path)
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.candidate and args.audit and args.output:
        result = report(args.candidate, json.loads(args.audit.read_text()))
        args.output.write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result, indent=2))
    else:
        parser.error('supply candidate directory, audit JSON and output path or --self-test')
