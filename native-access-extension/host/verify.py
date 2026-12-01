import json, subprocess, sys
exe=sys.argv[1]
for i in range(20):
    with subprocess.Popen([exe,"--extension-host-v1"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf-8") as p:
        def call(op):
            p.stdin.write(json.dumps({"op":op})+"\n");p.stdin.flush()
            line=p.stdout.readline()
            assert line, f"companion exited: {op}"
            return json.loads(line)
        try:
            assert call("status")["ok"] is False
            state=call("start");assert state["ok"] and not state["state"]["enabled"]
            assert call("status")["state"]["signedIn"] is False
            assert call("unrecognized")["ok"] is False
            assert call("pause")["state"]["enabled"] is False
            assert call("disconnect")["state"]["signedIn"] is False
            print(f"PASS {i+1}/20: actual companion process, start/status/pause/disconnect/unknown action",flush=True)
        finally:
            p.stdin.close()
            try:p.wait(timeout=5)
            except subprocess.TimeoutExpired:p.kill();p.wait();raise
