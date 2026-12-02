"""A tiny local viewer for rendered sheets: `agenteda show <Bench>` opens it, it refreshes when a PNG changes.

Stdlib only. One detached server per checkout (state in <state>/viewer.json), bound to 127.0.0.1, serving only the
renders directory. Port: $AGENTEDA_VIEWER_PORT or 8765, else a free one, so the URL survives a restart. It exits after
$AGENTEDA_VIEWER_IDLE seconds (default 1800) with no request; an open page polls, so it stays up while one is open.
`/live` says whether a page is watching, so `show` opens the browser only when none is. Run as
`python -m agenteda.viewer <renders-dir> <state-file>`.
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

PAGE = """<!doctype html><meta charset=utf-8><title>%(bench)s</title>
<style>body{margin:0;font:14px system-ui;background:#222;color:#ddd}header{padding:8px 16px;background:#111;position:sticky;top:0}
img{display:block;max-width:100%%;margin:12px auto;background:#fff}</style>
<header>%(bench)s <span id=s></span></header><main id=m></main>
<script>
const m=document.getElementById('m'),s=document.getElementById('s');let seen={};
async function tick(){try{const r=await fetch('/api/%(bench)s');const d=await r.json();
 for(const [f,t] of Object.entries(d)){if(seen[f]!==t){seen[f]=t;let i=document.getElementById(f);
  if(!i){i=document.createElement('img');i.id=f;i.alt=f;m.appendChild(i)}i.src='/%(bench)s/'+f+'?v='+t}}
 s.textContent='· live, '+Object.keys(d).length+' sheet(s)'}catch(e){s.textContent='· server stopped'}}
tick();setInterval(tick,1000);
addEventListener('pagehide',()=>navigator.sendBeacon('/bye'));
</script>"""


WATCHED_WITHIN = 120  # seconds: a hidden tab's timers can slow to about one a minute


class State:
    def __init__(self):
        self.last_any = self.last_poll = time.monotonic()
        self.polled = False  # a page has polled since the server started (and has not said bye)


def make_handler(root, st=None):
    st = st or State()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            st.last_any = time.monotonic()
            if self.path == "/bye":
                st.polled = False
            self.send(204, b"", "text/plain")

        def do_GET(self):
            st.last_any = time.monotonic()
            parts = [p for p in unquote(urlparse(self.path).path).split("/") if p]
            bench_ok = lambda b: b.isidentifier() or b.replace("-", "").replace(".", "").isalnum()  # noqa: E731
            if len(parts) == 1 and bench_ok(parts[0]) and (root / parts[0]).is_dir():
                return self.send(200, (PAGE % {"bench": parts[0]}).encode(), "text/html; charset=utf-8")
            if parts == ["live"]:
                idle = round(time.monotonic() - st.last_poll, 1) if st.polled else None
                return self.send(200, json.dumps({"root": str(root), "idle": idle}).encode(), "application/json")
            if len(parts) == 2 and parts[0] == "api" and bench_ok(parts[1]):
                st.last_poll, st.polled = time.monotonic(), True
                d = root / parts[1]
                state = {p.name: p.stat().st_mtime_ns for p in sorted(d.glob("sheet-*.png"))} if d.is_dir() else {}
                return self.send(200, json.dumps(state).encode(), "application/json")
            if len(parts) == 2 and bench_ok(parts[0]) and parts[1].startswith("sheet-") and parts[1].endswith(".png"):
                f = root / parts[0] / parts[1]
                if f.is_file():
                    return self.send(200, f.read_bytes(), "image/png")
            self.send(404, b"not found", "text/plain")
    H.state = st
    return H


def bind(handler, preferred=None):
    """Preferred port if free, else any free one."""
    try:
        return ThreadingHTTPServer(("127.0.0.1", int(preferred)), handler)
    except (OSError, TypeError, ValueError):
        return ThreadingHTTPServer(("127.0.0.1", 0), handler)


def serve(root, state_file, idle=None, port=None):
    idle = float(os.environ.get("AGENTEDA_VIEWER_IDLE", 1800)) if idle is None else idle
    handler = make_handler(Path(root))
    srv = bind(handler, os.environ.get("AGENTEDA_VIEWER_PORT", 8765) if port is None else port)
    Path(state_file).write_text(json.dumps({"pid": os.getpid(), "port": srv.server_address[1]}))

    def watchdog():
        while time.monotonic() - handler.state.last_any < idle:
            time.sleep(min(1.0, idle / 4))
        srv.shutdown()
    threading.Thread(target=watchdog, daemon=True).start()
    try:
        srv.serve_forever()
    finally:
        Path(state_file).unlink(missing_ok=True)


def live(base):
    """/live of a running viewer as a dict, or None if nothing answers."""
    try:
        return json.loads(urllib.request.urlopen(f"{base}/live", timeout=1).read())
    except Exception:
        return None


def watched(base):
    """True if a page is polling this viewer right now (so opening another tab would only duplicate it)."""
    d = live(base)
    return bool(d and d.get("idle") is not None and d["idle"] < WATCHED_WITHIN)


def ensure(state_dir, renders):
    """URL base of the running viewer for this checkout, starting one if needed (None if it cannot start)."""
    sf = Path(state_dir) / "viewer.json"
    try:
        base = f"http://127.0.0.1:{json.loads(sf.read_text())['port']}"
        if (live(base) or {}).get("root") == str(Path(renders)):
            return base
    except Exception:
        pass
    sf.unlink(missing_ok=True)
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}
    subprocess.Popen([sys.executable, "-m", "agenteda.viewer", str(renders), str(sf)], env=env, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        time.sleep(0.1)
        try:
            base = f"http://127.0.0.1:{json.loads(sf.read_text())['port']}"
            if (live(base) or {}).get("root") == str(Path(renders)):
                return base
        except Exception:
            continue
    return None


def open_browser(url):
    try:
        return webbrowser.open(url)
    except Exception:
        return False


if __name__ == "__main__":
    serve(sys.argv[1], sys.argv[2])
