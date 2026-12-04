"""Exercise the existing CI npm retry settings against a disposable loopback registry."""
import http.server
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import threading
import time

FLAGS = ['--no-save', '--package-lock=false', '--fetch-retries=3',
         '--fetch-retry-mintimeout=1000', '--fetch-retry-maxtimeout=10000',
         '--fetch-timeout=60000']
PACKAGE = 'confluence-ci-retry-fixture'
VERSION = '1.0.0'


def scenario(mode):
    counts = {'metadata': 0, 'tarball': 0}
    body = io.BytesIO()
    with tarfile.open(fileobj=body, mode='w:gz') as archive:
        data = json.dumps({'name': PACKAGE, 'version': VERSION}).encode()
        entry = tarfile.TarInfo('package/package.json')
        entry.size = len(data)
        archive.addfile(entry, io.BytesIO(data))
    package = body.getvalue()

    class Registry(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == '/' + PACKAGE:
                counts['metadata'] += 1
                if mode == 'missing':
                    self.send_error(404)
                    return
                if mode == 'outage' or (mode == 'transient' and counts['metadata'] <= 2):
                    self.send_error(503)
                    return
                url = f'http://127.0.0.1:{self.server.server_port}/fixture.tgz'
                data = json.dumps({'name': PACKAGE, 'dist-tags': {'latest': VERSION},
                                   'versions': {VERSION: {'name': PACKAGE, 'version': VERSION,
                                                         'dist': {'tarball': url}}}}).encode()
                kind = 'application/json'
            elif self.path == '/fixture.tgz':
                counts['tarball'] += 1
                data, kind = package, 'application/octet-stream'
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with tempfile.TemporaryDirectory() as folder, http.server.ThreadingHTTPServer(('127.0.0.1', 0), Registry) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            root = Path(folder)
            (root/'package.json').write_text('{"name":"fixture-root","version":"1.0.0","private":true}')
            registry = f'http://127.0.0.1:{server.server_port}/'
            env = {k:v for k,v in os.environ.items() if not k.lower().startswith('npm_config_') and not k.lower().endswith('_proxy')}
            env.update(NPM_CONFIG_USERCONFIG=str(root/'empty.npmrc'), NPM_CONFIG_GLOBALCONFIG=str(root/'global.npmrc'),
                       NPM_CONFIG_CACHE=str(root/'cache'), NPM_CONFIG_REGISTRY=registry,
                       NPM_CONFIG_AUDIT='false', NPM_CONFIG_FUND='false', NO_PROXY='127.0.0.1')
            started = time.monotonic()
            result = subprocess.run(['npm','install',*FLAGS,'--ignore-scripts',PACKAGE+'@'+VERSION],cwd=root,env=env,capture_output=True,text=True,timeout=35)
            elapsed = time.monotonic()-started
            if mode == 'transient':
                assert result.returncode == 0, result.stderr
                assert counts == {'metadata': 3, 'tarball': 1}, counts
                assert (root/'node_modules'/PACKAGE/'package.json').is_file()
            elif mode == 'missing':
                assert result.returncode != 0 and 'E404' in result.stderr, result.stderr
                assert counts == {'metadata': 1, 'tarball': 0}, counts
            else:
                assert result.returncode != 0 and 'E503' in result.stderr, result.stderr
                assert counts == {'metadata': 4, 'tarball': 0}, counts
            print('PASS npm',mode,counts,round(elapsed,2),'seconds',flush=True)
        finally:
            server.shutdown()
            thread.join(timeout=2)


if __name__ == '__main__':
    for mode in ('transient','missing','outage'):
        scenario(mode)
