"""eda.local: the script side (ranking, reply checks, splice, request shape). No model needed."""
import ast
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from eda import local

SRC = '''import os


def f(xs):
    """Double the non-None values."""
    out = []
    for x in xs:
        if x is not None:
            out.append(x * 2)
    return out


class C:
    def m(self, a):
        if a:
            if a > 1:
                for i in range(a):
                    while i:
                        i -= 1
        return a
'''


def node(src, q):
    return local.find(ast.parse(src), q)


def test_functions_and_depth():
    tree = ast.parse(SRC)
    assert [q for q, _ in local.functions(tree)] == ["f", "C.m"]
    assert local.depth(node(SRC, "f")) == 2
    assert local.depth(node(SRC, "C.m")) == 4


def test_check_reply_accepts_shorter_drop_in():
    reply = '```python\ndef f(xs):\n    """Double the non-None values."""\n    return [x * 2 for x in xs if x is not None]\n```'
    new, why = local.check_reply(SRC, node(SRC, "f"), reply)
    assert why == ""
    ns = {}
    exec(new, ns)
    assert ns["f"]([1, None, 3]) == [2, 6]
    assert "class C:" in new and "import os" in new


def test_check_reply_rejects():
    n = node(SRC, "f")
    assert local.check_reply(SRC, n, "```python\ndef g(xs):\n    return xs\n```")[1].startswith("name changed")
    assert local.check_reply(SRC, n, "```python\ndef f(ys):\n    \"\"\"Double the non-None values.\"\"\"\n    return ys\n```")[1] == "parameters changed"
    assert local.check_reply(SRC, n, "```python\ndef f(xs):\n    return xs\n```")[1] == "docstring changed"
    assert local.check_reply(SRC, n, "not python (")[1] == "reply does not parse"
    same = "```python\n" + "".join(SRC.splitlines(keepends=True)[3:11]) + "```"
    assert local.check_reply(SRC, n, same)[1].startswith("not shorter")


def test_check_reply_rejects_comment_deletion():
    src = SRC.replace("out = []", "out = []  # kept values")
    reply = '```python\ndef f(xs):\n    """Double the non-None values."""\n    return [x * 2 for x in xs if x is not None]\n```'
    assert local.check_reply(src, node(src, "f"), reply)[1] == "comments removed"


def test_splice_method_keeps_indent():
    new = local.splice(SRC, node(SRC, "C.m"), "def m(self, a):\n    return a\n")
    assert "    def m(self, a):\n        return a\n" in new
    ast.parse(new)


def test_hotspots_flags_duplicates(tmp_path, monkeypatch):
    body = "    t = 0\n    for v in xs:\n        if v:\n            t += v\n    print(t)\n    return t\n"
    (tmp_path / "m.py").write_text(f"def a(xs):\n{body}\n\ndef b(ys):\n{body.replace('xs', 'ys')}")
    monkeypatch.setattr(local, "ROOT", tmp_path)
    rows = local.hotspots(["m.py"])
    assert {r[2] for r in rows} == {"a", "b"} and all(r[5] == 1 for r in rows)


def test_chat_request_shape():
    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            out = json.dumps({"choices": [{"message": {"content": "hi"}}], "timings": {"predicted_per_second": 9}})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(out.encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.handle_request, daemon=True).start()
    text, t = local.chat("q", url=f"http://127.0.0.1:{srv.server_port}")
    assert text == "hi" and t["predicted_per_second"] == 9
    assert seen["chat_template_kwargs"] == {"enable_thinking": False} and seen["cache_prompt"] is True
    assert seen["messages"][0]["content"] == local.SYSTEM
    assert seen["temperature"] == 0.2 and "response_format" not in seen


def test_chat_schema_and_temperature(monkeypatch):
    seen = {}

    def urlopen(req, timeout):
        seen.update(json.loads(req.data))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "[]"}}]}).encode())
    monkeypatch.setattr(local.urllib.request, "urlopen", urlopen)
    assert local.chat("q", temperature=0.0, schema={"type": "array"}) == ("[]", {})
    assert seen["temperature"] == 0.0
    assert seen["response_format"]["json_schema"]["schema"] == {"type": "array"}
