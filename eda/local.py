"""Local model (llama-server, e.g. Qwen3.5-9B) for grunt work, to save cloud tokens. Stdlib only.

The model is called directly on llama-server's OpenAI endpoint (never through a cloud-fallback router), with
thinking off, a fixed system prompt first (prompt-cache reuse) and one small job per request. Every result passes a
script gate before it is kept; Claude reads only the one-line summaries.

    python -m eda.local status [--url <u>]
        Server, model, context and a one-request speed check (tokens/s). Exit 2 when the server is down.
    python -m eda.local hotspots [--top <n>] [<path> ...]
        Rank functions by size, nesting depth and duplicate bodies (default paths: eda/). One line per function.
    python -m eda.local refactor [--top <n> | --target <path>:<qualname>] [--no-gate] [--url <u>]
        For each target function: send it (with its callers) to the local model, splice the reply in only when it
        parses, keeps the name, parameters and docstring, and is shorter; then run the gate (pytest -x and
        eda.check). A failed gate restores the file. One retry with the failure fed back. One line per target,
        then a total; details in out/local/refactor.jsonl.
"""
import ast
import io
import json
import re
import subprocess
import sys
import textwrap
import time
import tokenize
import urllib.request
from pathlib import Path

from .part import ROOT

URL = "http://127.0.0.1:8080"
LOG = ROOT / "out" / "local" / "refactor.jsonl"
GATE = ([sys.executable, "-m", "pytest", "-q", "-x"], [sys.executable, "-m", "eda.check"])

SYSTEM = """You refactor ONE Python function. Reply with ONLY the complete new function in one ```python block.
Keep exactly: the name, the parameters and defaults, the docstring, return values, printed text, exceptions and
their messages, side effects, every number and string literal. Make it shorter and clearer: remove duplication,
needless temporaries and dead branches; prefer comprehensions, early returns, any/all, dict.get, enumerate, zip.
Use only names already imported in the module; add no imports. If no safe improvement exists, return it unchanged."""


def chat(user, max_tokens=2048, url=URL, system=SYSTEM, temperature=0.2, schema=None):
    """One request, thinking off; schema (a JSON schema) constrains the reply. Returns (content, timings dict)."""
    body = {"model": "local", "temperature": temperature, "max_tokens": max_tokens, "cache_prompt": True,
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema}}
    req = urllib.request.Request(f"{url}/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        reply = json.load(r)
    return reply["choices"][0]["message"]["content"] or "", reply.get("timings", {})


def functions(tree):
    """[(qualname, node)] for module-level functions and methods of module-level classes."""
    out = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((node.name, node))
        elif isinstance(node, ast.ClassDef):
            out += [(f"{node.name}.{n.name}", n) for n in node.body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    return out


COMPOUND = (ast.If, ast.For, ast.While, ast.With, ast.Try)


def depth(node):
    """Deepest nesting of compound statements (if, for, while, with, try) under node."""
    return max((depth(c) + isinstance(c, COMPOUND) for c in ast.iter_child_nodes(node)), default=0)


def _shape(node):
    """A body's structure with names erased, so copies with renamed variables compare equal."""
    node = ast.parse(ast.unparse(node))
    for n in ast.walk(node):
        for f in ("id", "arg", "name", "attr"):
            if isinstance(getattr(n, f, None), str):
                setattr(n, f, "_")
    return ast.dump(node, annotate_fields=False)


def _span(node):
    return min([d.lineno for d in node.decorator_list] + [node.lineno]), node.end_lineno


def hotspots(paths=None):
    """[(score, path, qualname, lines, depth, dups)] sorted by score, highest first."""
    files = [f for p in (paths or ["eda"]) for f in ((ROOT / p).rglob("*.py") if (ROOT / p).is_dir() else [ROOT / p])]
    rows, shapes = [], {}
    for f in sorted(files):
        for q, node in functions(ast.parse(f.read_text())):
            a, b = _span(node)
            s = _shape(ast.Module(body=node.body, type_ignores=[])) if b - a >= 6 else None
            shapes.setdefault(s, []).append(q)
            rows.append([f.relative_to(ROOT).as_posix(), q, b - a + 1, depth(node), s])
    out = []
    for path, q, n, d, s in rows:
        dups = len(shapes[s]) - 1 if s else 0
        out.append((n + 10 * max(0, d - 3) + 15 * dups, path, q, n, d, dups))
    return sorted(out, reverse=True)


def code_block(text):
    m = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip("\n")


def same_api(old, new):
    """'' when name, parameters and docstring match, else the reason."""
    if old.name != new.name:
        return f"name changed to {new.name}"
    if ast.dump(old.args) != ast.dump(new.args):
        return "parameters changed"
    if ast.get_docstring(old) != ast.get_docstring(new):
        return "docstring changed"
    return ""


def splice(src, node, new_code):
    """src with node's lines (decorators included) replaced by new_code, indented to node's column."""
    lines = src.splitlines(keepends=True)
    a, b = _span(node)
    body = textwrap.indent(textwrap.dedent(new_code).rstrip() + "\n", " " * node.col_offset)
    return "".join(lines[:a - 1]) + body + "".join(lines[b:])


def find(tree, qualname):
    return dict(functions(tree)).get(qualname)


def callers(name, limit=6):
    """Up to limit 'file:line: text' lines that call name (eda/ and tests/)."""
    pat, hits = re.compile(rf"\b{re.escape(name)}\("), []
    for f in sorted((ROOT / "eda").rglob("*.py")) + sorted((ROOT / "tests").glob("*.py")):
        for i, line in enumerate(f.read_text().splitlines(), 1):
            if pat.search(line) and not line.lstrip().startswith(("def ", "async def ")):
                hits.append(f"{f.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
                if len(hits) >= limit:
                    return hits
    return hits


def gate():
    """'' when every gate command passes, else the tail of the first failure."""
    for cmd in GATE:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        if p.returncode:
            lines = (p.stdout + p.stderr).strip().splitlines()
            return next((ln for ln in lines if ln.startswith(("FAILED", "ERROR", "FAIL:"))), lines[-1])[:300]
    return ""


def comments(code):
    """Number of comment lines and trailing comments (a '#' outside strings)."""
    try:
        return sum(t.type == tokenize.COMMENT for t in tokenize.generate_tokens(io.StringIO(code).readline))
    except (tokenize.TokenError, SyntaxError):
        return 0


def check_reply(src, node, reply):
    """(new_src, '') when the reply is a valid shorter drop-in, else (None, reason)."""
    new = code_block(reply)
    try:
        new_node = ast.parse(textwrap.dedent(new)).body[0]
    except (SyntaxError, IndexError):
        return None, "reply does not parse"
    if not isinstance(new_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None, "reply is not a function"
    why = same_api(node, new_node)
    if why:
        return None, why
    a, b = _span(node)
    old = "".join(src.splitlines(keepends=True)[a - 1:b])
    if comments(new) < comments(old):
        return None, "comments removed"
    if len(ast.unparse(new_node).splitlines()) >= len(ast.unparse(node).splitlines()):
        return None, "not shorter (code lines, comments not counted)"
    out = splice(src, node, new)
    try:
        ast.parse(out)
    except SyntaxError:
        return None, "file does not parse after splice"
    return out, ""


def refactor_one(path, qualname, url=URL, run_gate=True):
    """Try one function; returns a result dict (also appended to the log)."""
    f = ROOT / path
    src = f.read_text()
    node = find(ast.parse(src), qualname)
    res = {"path": path, "func": qualname, "result": "skip", "why": "", "before": 0, "after": 0, "sec": 0.0}
    if node is None:
        res["why"] = "not found"
        return _log(res)
    a, b = _span(node)
    res["before"] = res["after"] = b - a + 1
    imports = "\n".join(ast.unparse(n) for n in ast.parse(src).body if isinstance(n, (ast.Import, ast.ImportFrom)))
    fn = textwrap.dedent("".join(src.splitlines(keepends=True)[a - 1:b]))
    user = (f"Module {path} imports:\n{imports}\n\nCallers:\n" + ("\n".join(callers(node.name)) or "(none)")
            + f"\n\nFunction:\n```python\n{fn}```")
    t0, why = time.time(), ""
    for _ in range(2):
        reply, _t = chat(user + (f"\n\nYour last attempt was rejected: {why}. Try again." if why else ""),
                         max_tokens=max(512, len(fn) // 2), url=url)
        new_src, why = check_reply(src, node, reply)
        if new_src is None:
            continue
        f.write_text(new_src)
        why = gate() if run_gate else ""
        if not why:
            res.update(result="kept", after=b - a + 1 - (len(src.splitlines()) - len(new_src.splitlines())))
            break
        f.write_text(src)
        why = f"gate: {why}"
    res["why"], res["sec"] = why, round(time.time() - t0, 1)
    if res["result"] != "kept":
        res["result"] = "rejected"
    return _log(res)


def _log(res):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as fh:
        fh.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), **res}) + "\n")
    print(f"{res['result']:8} | {res['path']}:{res['func']} | {res['before']}->{res['after']} lines | "
          f"{res['sec']}s | {res['why']}", flush=True)
    return res


def status(url=URL):
    try:
        with urllib.request.urlopen(f"{url}/props", timeout=5) as r:
            p = json.load(r)
    except OSError as e:
        print(f"DOWN | {url} | {e}")
        return 2
    _c, t = chat("Reply with the word OK.", max_tokens=8, url=url, system="You are terse.")
    print(f"UP | {url} | {Path(p.get('model_path', '?')).name} | ctx {p.get('default_generation_settings', {}).get('n_ctx')}"
          f" | gen {t.get('predicted_per_second', 0):.1f} tok/s | prompt {t.get('prompt_per_second', 0):.1f} tok/s"
          f" | thinking off")
    return 0


def main(argv):
    if not argv or argv[0] not in ("status", "hotspots", "refactor"):
        print(__doc__)
        return 1
    cmd, rest, opts, paths = argv[0], argv[1:], {}, []
    flags = {"--no-gate"}
    while rest:
        a = rest.pop(0)
        if a in flags:
            opts[a] = True
        elif a.startswith("--"):
            opts[a] = rest.pop(0)
        else:
            paths.append(a)
    url = opts.get("--url", URL)
    if cmd == "status":
        return status(url)
    if cmd == "hotspots":
        for score, path, q, n, d, dups in hotspots(paths)[:int(opts.get("--top", 20))]:
            print(f"{score:4} | {path}:{q} | {n} lines | depth {d} | {dups} duplicates")
        return 0
    if status(url):
        return 2
    if "--target" in opts:
        path, q = opts["--target"].split(":", 1)
        targets = [(path, q)]
    else:
        targets = [(p, q) for _s, p, q, *_r in hotspots(paths)[:int(opts.get("--top", 10))]]
    results = [refactor_one(p, q, url, not opts.get("--no-gate")) for p, q in targets]
    kept = [r for r in results if r["result"] == "kept"]
    print(f"total | {len(results)} tried | {len(kept)} kept | "
          f"{sum(r['before'] - r['after'] for r in kept)} lines removed | log {LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
