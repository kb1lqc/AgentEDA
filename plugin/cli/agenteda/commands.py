"""The P3 commands. Each wraps the repo's own tools (docs/command-map.md) and reports through core.Result."""

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import jobs as J
from . import labels as L
from . import viewer
from .core import Result, Usage, first_line, git, log_path, parts_version, py_json, python, run_tool


def _cache_label(ws, line):
    """The label line the status line shows (statusline.py reads it; never a source of truth)."""
    try:
        (ws.state / "label.txt").write_text((line or "") + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- status

def status(ws, a):
    r = Result("status")
    r.log = log_path(ws, "status")
    js = J.load(ws)
    resumed = J.resume(ws) if a.brief else []
    jc = J.counts(J.load(ws) if resumed else js)
    if ws.kind == "parts":
        labs = L.part_labels(ws, r.log)
        if labs is None and not (ws.parts / "lib" / "label.py").is_file():
            r.label = "no label (this library release predates lib.label)"
        elif labs is None:
            r.broken, r.label = True, "no label"
            r.findings.append("lib.label missing or failed in this checkout (see log)")
            r.next = "python3 -m lib.label --all"
        else:
            r.label, c = L.summarize_parts(labs)
            r.counts.update(c)
            tag = L.latest_tag(ws.root)
            rel = L.parts_released(ws, r.log, tag)
            if tag:
                was = L.summarize_parts(rel)[0] if rel else "no label (before lib.label)"
                if was != r.label:
                    r.findings.append(f"released as {tag}: {was}; now {r.label}")
            for x in sorted(labs, key=lambda x: (L.ORDER.index(x["maturity"]), x["value"])):
                if x["maturity"] != "REVIEWED":
                    r.findings.append(f"{x['value']}: {x['maturity']} · fp {x['footprint']} ({'; '.join(x['reasons'])})")
            r.data = {"parts": {x["value"]: {k: x[k] for k in ("maturity", "footprint", "counts", "reasons")} for x in labs}}
    else:
        now = L.report_labels(ws.root)
        low = L.lowest_line(now.values())
        if low:
            mats = [v.split(" · ")[0] for v in now.values() if v]
            r.label = " · ".join([low.split(" · ")[0]] + [f"{mats.count(m)} of {len(now)} reports {m}"
                                                          for m in L.ORDER if mats.count(m)])
        else:
            r.label = "no label (reports predate labels)"
        tag = L.latest_tag(ws.root)
        was = L.report_labels(ws.root, tag) if tag else {}
        for b, line in now.items():
            r.findings.append(f"{b}: {line or 'no label line (rerun the analysis)'}")
            if tag and was.get(b) != line:
                r.findings.append(f"{b}: released as {tag}: {was.get(b) or 'no label'}; now {line or 'no label'}")
        pv = parts_version(ws.root)
        r.counts.update(benches=len(now), library=pv)
        r.data = {"reports": now, "released": {"tag": tag, "reports": was}, "parts_version": pv}
    r.counts.update({f"jobs {k}": v for k, v in jc.items() if k in ("running", "queued", "stalled", "failed") and v})
    if jc["running"] and not a.brief:
        r.findings.append(f"{jc['running']} check jobs still running: a CHECKED label may arrive in a later session "
                          "(agenteda jobs)")
    if resumed:
        r.findings.insert(0, f"resumed {len(resumed)} stalled or queued jobs: {', '.join(resumed)}")
    _cache_label(ws, r.label)
    return r


# ---------------------------------------------------------------- verify

def verify(ws, a):
    r = Result("verify")
    r.log = log_path(ws, "verify")
    if ws.kind == "parts":
        argv = [python(), "tools/verify.py", *a.args]
    elif a.ci:
        argv = [python(), "tools/preflight.py", *a.args]
    else:
        argv = [python(), "tools/verify.py", *a.args]
    rc, out = run_tool(ws, argv, r.log)
    line = first_line(out, ("PASS", "FAIL", "PARITY", "RESULT"))
    r.broken = rc != 0 or "PARITY MISMATCH" in out
    r.counts["tool"] = Path(argv[1]).name
    r.findings.append(line[:400])
    for x in out.splitlines():
        if x.startswith(("unittest:", "FAIL", "  ")) and x.strip() and x != line and len(r.findings) < 6:
            r.findings.append(x.strip()[:300])
    if ws.kind == "blocks" and not a.ci:
        rc2, out2 = run_tool(ws, [python(), "tools/equations.py", "check"], r.log)
        r.findings.insert(1, first_line(out2, ("PASS", "FAIL"))[:300])
        r.broken = r.broken or rc2 != 0
    st = status(ws, type("A", (), {"brief": False})())
    r.label = st.label
    if r.broken:
        r.next = f"read the first failure in the log, fix it, then agenteda verify{' --ci' if a.ci else ''}"
    return r


# ---------------------------------------------------------------- review list

REVIEW_CODE = r'''
import json, sys, tomllib
from pathlib import Path
from lib import component as C, label as Lb, review_status as R
items = []
root = Path(".")
blocks = json.loads(sys.argv[1])  # {block: [library-inputs rows]} or {} for the whole library
dirs = sorted(p.parent for p in root.glob("components/*/*/component.toml"))
feeds = {}
for b, rows in blocks.items():
    for row in rows:
        if row.get("dir"):
            feeds.setdefault((row["dir"], row["key"]), set()).add(b)
for d in dirs:
    rel = d.as_posix()
    if blocks and not any(k[0] == rel for k in feeds):
        continue
    lab = Lb.part_label(d, root, gates=False)
    raw = tomllib.loads((d / "component.toml").read_text())
    land = set((raw.get("land") or {}).values())
    if lab["footprint"] != "VERIFIED":
        items.append({"part": d.name, "row": "footprint", "cause": "footprint " + lab["footprint"],
                      "layout": True, "feeds": sorted({b for (dd, _), bs in feeds.items() if dd == rel for b in bs}),
                      "why": "; ".join(lab["footprint_findings"])})
    params = raw.get("param") or {}
    if blocks:  # every row an analysis read that lacks a current human stamp (the report label's unstamped rows)
        for (dd, key), bs in sorted(feeds.items()):
            if dd != rel:
                continue
            if key not in params:  # a catalog.csv row of a selected part: checked by the export record, not stamped
                continue
            state, reason = C._review(d, key, params[key].get("verified"), local_pdf=False, params=params)
            if reason:
                items.append({"part": d.name, "row": key, "cause": reason, "layout": key in land or key.startswith("land_"),
                              "feeds": sorted(bs), "why": state or ""})
        continue
    r = R.review(d, root, local_pdf=False)
    for key, st in sorted(r["status"].items()):
        if st != R.NEEDS:
            continue
        if blocks and (rel, key) not in feeds and key != "pinout":
            continue
        stamp = (params.get(key) or {}).get("verified")
        state, reason = C._review(d, key, stamp, local_pdf=False, params=params) if key != "pinout" else (None, "pinout not stamped")
        items.append({"part": d.name, "row": key, "cause": reason or "no stamp", "layout": key == "pinout" or key in land
                      or key.startswith("land_"), "feeds": sorted(feeds.get((rel, key), [])), "why": state or ""})
print("\n@@JSON@@\n" + json.dumps(items))
'''


def review_list(ws, a):
    r = Result("review list")
    r.log = log_path(ws, "review-list")
    blocks = {}
    if ws.kind == "blocks":
        for f in sorted(ws.root.glob("benches/*/docs/design-analysis/library-inputs.json")):
            blocks[f.parent.parent.parent.name] = json.loads(f.read_text())
    rc, items = py_json(ws, ws.parts, REVIEW_CODE, r.log, json.dumps(blocks))
    if items is None:
        r.broken = True
        r.findings.append(f"cannot read the review ledger in {ws.parts} (see log)")
        r.next = "agenteda status"
        return r
    if ws.kind == "blocks":
        rc2, out = run_tool(ws, [python(), "-c", FORMULA_CODE], r.log)
        try:
            items += json.loads(out[out.index("\n@@JSON@@\n") + 10:])
        except ValueError:
            r.findings.append("equation states unavailable (see log)")
    if a.layout_critical:
        items = [i for i in items if i["layout"]]
    r.counts.update(items=len(items), layout=sum(i["layout"] for i in items))
    if a.by_cause:
        groups = {}
        for i in items:
            groups.setdefault(i["cause"], []).append(i)
        for cause, its in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            r.findings.append(f"{cause}: {len(its)} ({', '.join(sorted({i['part'] for i in its}))[:200]})")
    elif a.feeds:
        groups = {}
        for i in items:
            for b in i["feeds"] or ["(no block)"]:
                groups.setdefault(b, []).append(i)
        for b, its in sorted(groups.items()):
            r.findings.append(f"{b}: {len(its)} items ({sum(x['layout'] for x in its)} layout-critical)")
    else:
        for i in sorted(items, key=lambda i: (not i["layout"], i["part"], i["row"])):
            fb = f" -> {', '.join(i['feeds'])}" if i["feeds"] else ""
            r.findings.append(f"{i['part']}:{i['row']} · {i['cause']}{' · layout' if i['layout'] else ''}{fb}")
    r.data = {"items": items}
    st = status(ws, type("A", (), {"brief": False})())
    r.label = st.label
    if items:
        r.next = "a person stamps these (mentor only): tools/review.py in AgentEDA-Parts; agents never stamp"
    return r


FORMULA_CODE = r'''
import json, sys
sys.path.insert(0, "tools")
import equations as E
repo = E.Repo(E.ROOT)
used = {}
for f in sorted(E.ROOT.glob("benches/*/docs/design-analysis/equation-cases.json")):
    d = json.loads(f.read_text())
    for c in (d.get("cases", []) if isinstance(d, dict) else d):
        if isinstance(c, dict) and c.get("id"):
            used.setdefault(c["id"], set()).add(f.parts[-4])
items = [{"part": "formula", "row": i, "cause": "formula " + e.state, "layout": False, "feeds": sorted(used.get(i, [])),
          "why": ""} for i, e in sorted(repo.by_id.items()) if e.state != "HUMAN_VERIFIED" and i in used]
print("\n@@JSON@@\n" + json.dumps(items))
'''


# ---------------------------------------------------------------- part

def _need_parts(ws, what):
    if ws.kind != "parts":
        raise Usage(f"part {what} runs in an AgentEDA-Parts checkout (library parts live there); cd {ws.parts}")


def part_new(ws, a, quick=False):
    _need_parts(ws, "quick" if quick else "new")
    r = Result("part quick" if quick else "part new")
    r.log = log_path(ws, "part")
    argv = [python(), "tools/scaffold.py", a.mfr, a.value, "--datasheet-url", a.datasheet_url or ""]
    if quick:
        argv.append("--quick")
    if a.stock_footprint:
        argv += ["--stock-footprint", a.stock_footprint]
    if a.kicad_footprints:
        argv += ["--kicad-footprints", a.kicad_footprints]
    rc, out = run_tool(ws, argv, r.log)
    r.broken = rc != 0
    summary = first_line(out, ("scaffold",))
    r.findings += [x for x in out.splitlines() if " | FAIL | " in x or " | UNSURE | " in x or " | PLACEHOLDER | " in x]
    r.findings.insert(0, summary)
    if r.broken:
        r.next = "fix the FAIL items (vendor files in docs/vendor/<Value>/, --datasheet-url), then rerun"
        return r
    d = next(ws.root.glob(f"components/*/{a.value}"), None)
    if quick:
        if a.pdf:
            idx_dir = r.log.with_suffix(".ds_index")
            run_tool(ws, [python(), "tools/ds_index.py", a.pdf, "--out", str(idx_dir), "--no-crops"], r.log)
            idx = idx_dir / "index.json"
            sym = d / f"{a.value}.kicad_sym"
            rc2, out2 = run_tool(ws, [python(), "tools/pins_from_sym.py", str(sym), "--datasheet-index", str(idx)], r.log)
            r.findings.append("symbol vs DS pin table: " + (out2.strip().splitlines() or ["?"])[-1])
        j = J.start(ws, "part-check", J.part_check_argv(ws, a.value), cwd=ws.parts)
        r.counts["job"] = j["id"]
        r.next = (f"fill [part], [[pin]] function and cite from the DS (docs/briefs/extractor.md; only the rows the design "
                  f"needs), then agenteda part status {a.value}")
    else:
        r.next = f"extract per docs/briefs/orchestrator.md, then agenteda verify {d.relative_to(ws.root) if d else ''}"
    r.label = "DRAFT · fp " + ("PLACEHOLDER" if a.stock_footprint else "UNCHECKED")
    return r


def part_status(ws, a):
    r = Result("part status")
    r.log = log_path(ws, "part-status")
    rc, out = run_tool(ws, [python(), "tools/status.py", *a.values, "--json"], r.log, cwd=ws.parts)
    if rc == 2:
        raise Usage(f"unknown part: {' '.join(a.values)} (agenteda status lists the parts)")
    try:
        rows = json.loads(out[out.index("["):])
    except ValueError:
        r.broken = True
        r.findings.append("tools/status.py gave no JSON (see log)")
        return r
    r.label = L.lowest_line([x.get("label_line") for x in rows]) if all("label_line" in x for x in rows) else \
        "no label (library predates lib.label)"
    r.counts.update(parts=len(rows), released=sum(x["released"] for x in rows))
    for x in rows:
        head = "RELEASED" if x["released"] else "NOT RELEASED"
        r.findings.append(f"{x['value']}: {x.get('label_line', '?')}; {head}, {x['checked']} of {x['matters']} rows checked")
        lab = x.get("label") or {}
        r.findings += [f"{x['value']} footprint: {f}" for f in lab.get("footprint_findings", [])]
        if x["needs_check"]:
            r.findings.append(f"{x['value']} needs a check: {', '.join(x['needs_check'][:12])}"
                              + (" ..." if len(x["needs_check"]) > 12 else ""))
    r.data = {"parts": rows}
    return r


# ---------------------------------------------------------------- jobs

def jobs_cmd(ws, a):
    if a.action == "_run":
        return J.run(ws, a.id)
    r = Result("jobs")
    if a.action == "start":
        if a.kind == "verify":
            argv = [python(), "tools/verify.py"]
            j = J.start(ws, "verify", argv)
        elif a.kind == "part-check":
            argv = J.part_check_argv(ws, a.value or "")
            if not argv:
                raise Usage(f"unknown part {a.value!r} in {ws.parts}")
            j = J.start(ws, "part-check", argv, cwd=ws.parts)
        else:
            raise Usage("jobs start verify | part-check <Value>")
        r.findings.append(f"started {j['id']} ({' '.join(j['argv'])[:120]})")
    elif a.action == "resume":
        ids = J.resume(ws)
        r.findings.append(f"resumed {len(ids)}: {', '.join(ids)}" if ids else "nothing to resume")
    js = J.load(ws)
    r.counts.update({k: v for k, v in J.counts(js).items() if v})
    for j in reversed(js[-20:]):
        r.findings.append(f"{j['id']}: {j['state']}" + (f" · {j['verdict']}" if j.get("verdict") else "")
                          + f" · log {j['log']}")
    r.data = {"jobs": js}
    return r


# ---------------------------------------------------------------- doctor

SETUP_ENV = Path(__file__).resolve().parents[2] / "scripts" / "setup-env.sh"


def _ci_pin(root, key):
    wf = Path(root) / ".github" / "workflows" / "verify.yml"
    m = re.search(rf"^\s*{key}:\s*(\S+)", wf.read_text(encoding="utf-8") if wf.is_file() else "", re.M)
    return m.group(1) if m else ""


def _tool_version(argv):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        return (r.stdout + r.stderr).strip() if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def doctor(ws, a):
    """Read-only: is every tool this repo's scripts need installed at the version its CI pins? Never installs; the
    fix is plugin/scripts/setup-env.sh (Linux root). Does not touch docker: KiCad via docker counts as on demand."""
    r = Result("doctor")
    r.log = log_path(ws, "doctor")
    checks = {}

    def check(name, ok, detail):
        checks[name] = {"ok": bool(ok), "detail": detail}

    py = python()
    v = _tool_version([py, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"])
    check("python3.12", v == "3.12", f"{py}: {v or 'does not run'} (CI uses 3.12; $AGENTEDA_PYTHON or python3.12)")
    check("matplotlib", _tool_version([py, "-c", "import matplotlib"]) is not None, "import matplotlib with " + py)
    pin = _ci_pin(ws.root, "PCB_VERSION")
    if pin:
        found = {n: _tool_version([n, "--version"]) for n in ("pcb", f"pcb-{pin.lstrip('v')}") if shutil.which(n)}
        ok = any(pin.lstrip("v") in (o or "") for o in found.values())
        check(f"pcb {pin}", ok, "; ".join(f"{n}: {o}" for n, o in found.items()) or "pcb is not on PATH")
    else:
        check("pcb", shutil.which("pcb"), "pcb on PATH (no PCB_VERSION pin in .github/workflows/verify.yml)")
    check("pdftoppm", shutil.which("pdftoppm"), "poppler, renders schematic sheets")
    if ws.kind == "blocks":
        check("zsh", shutil.which("zsh"), "runs tools/schematic/*.sh")
        local = os.environ.get("KICAD_CLI") or shutil.which("kicad-cli") or Path(MAC_KICAD).is_file()
        wrapper = (ws.root / ".github" / "scripts" / "kicad-cli").is_file() and shutil.which("docker")
        check("kicad", local or wrapper,
              "kicad-cli found" if local else "on demand through docker (agenteda show starts it and pulls the image)"
              if wrapper else "no kicad-cli and no docker")
    bad = [n for n, c in checks.items() if not c["ok"]]
    r.counts = {"missing": len(bad)}
    r.findings = [f"{n}: {checks[n]['detail']}" for n in bad]
    r.broken = bool(bad)
    r.data = {"checks": checks, "setup_script": str(SETUP_ENV)}
    if bad:
        r.next = f"bash {SETUP_ENV} (Debian/Ubuntu as root; elsewhere install the tools listed)"
    with open(r.log, "a", encoding="utf-8") as f:
        f.write(json.dumps(checks, indent=1) + "\n")
    return r


# ---------------------------------------------------------------- show

DOCKERD_WAIT = 40  # seconds for a freshly started daemon to answer
PULL_WAIT = 600  # seconds for the one-time KiCad image pull
MAC_KICAD = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"


def _docker_up():
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _start_dockerd(log):
    """Start a daemon only where nothing else can: root with dockerd installed (a container). Docker Desktop and
    systemd hosts have no dockerd on this path or are not root, so they are left alone. True when it answers."""
    if not (hasattr(os, "geteuid") and os.geteuid() == 0 and shutil.which("dockerd")):
        return False
    with open(log, "a", encoding="utf-8") as f:
        f.write("$ dockerd  (started detached by agenteda show: no docker daemon was running)\n")
        f.flush()
        try:
            subprocess.Popen(["dockerd"], stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError:
            return False
    deadline = time.monotonic() + DOCKERD_WAIT
    while time.monotonic() < deadline:
        if _docker_up():
            return True
        time.sleep(1)
    return False


def find_kicad(ws, log):
    """(env for the repo tools, None) when a kicad-cli can run, else ({}, the reason). Order: $KICAD_CLI, PATH, the macOS
    app (the repo scripts' own default), then the repo's docker wrapper: start the daemon where that is safe, pull the
    pinned image when it is missing, so a fresh container needs no setup."""
    if os.environ.get("KICAD_CLI"):
        return {}, None
    if shutil.which("kicad-cli"):
        return {"KICAD_CLI": shutil.which("kicad-cli")}, None
    if Path(MAC_KICAD).is_file():
        return {}, None
    wrapper = ws.root / ".github" / "scripts" / "kicad-cli"
    if not wrapper.is_file():
        return {}, "no kicad-cli on PATH (install KiCad 10 or set KICAD_CLI)"
    if not shutil.which("docker"):
        return {}, "no kicad-cli on PATH and no docker for .github/scripts/kicad-cli"
    tag = os.environ.get("KICAD_IMAGE_TAG", "")
    if not tag:
        wf = ws.root / ".github" / "workflows" / "verify.yml"
        m = re.search(r"^\s*KICAD_IMAGE_TAG:\s*(\S+)", wf.read_text(encoding="utf-8") if wf.is_file() else "", re.M)
        tag = m.group(1) if m else ""
    if not tag:
        return {}, "no kicad-cli on PATH and no KICAD_IMAGE_TAG (env or .github/workflows/verify.yml)"
    if not _docker_up() and not _start_dockerd(log):
        return {}, "no kicad-cli on PATH and the docker daemon is not running (start Docker, or install KiCad 10)"
    image = f"kicad/kicad:{tag}"
    have = subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode == 0
    if not have:
        rc, out = run_tool(ws, ["docker", "pull", "-q", image], log, timeout=PULL_WAIT)
        if rc != 0:
            return {}, f"docker could not pull {image}: {first_line(out) or 'see the log'}"
    return {"KICAD_CLI": str(wrapper), "KICAD_IMAGE_TAG": tag}, None


def show(ws, a):
    r = Result("show")
    r.log = log_path(ws, "show")
    if ws.kind != "blocks":
        raise Usage("show runs in an AgentEDA-Blocks checkout (bench sheets live there)")
    bench = ws.root / "benches" / a.bench
    if not bench.is_dir():
        raise Usage(f"no bench {a.bench}: {', '.join(p.name for p in sorted((ws.root / 'benches').glob('*/')))}")
    if a.what == "report":
        pdf = bench / "docs" / "design-analysis.pdf"
        r.findings.append(str(pdf))
        r.data = {"path": str(pdf)}
        r.broken = not pdf.is_file()
        return r
    r.label = L.report_labels(ws.root).get(a.bench) or None  # the bench's computed label line, as `status` shows it
    kc, why = find_kicad(ws, r.log)
    if why:
        r.broken = True
        r.next = why
        r.data = {"paths": []}
        return r
    if a.what == "pdf":
        rc, out = run_tool(ws, ["zsh", "tools/schematic/export_pdf.sh", f"benches/{a.bench}"], r.log, env=kc)
        pdfs = sorted((bench / "docs").glob("*.pdf"))
        r.broken = rc != 0
        r.findings += [str(p) for p in pdfs if p.name != "design-analysis.pdf"]
    else:
        render = ws.parts / "tools" / "schematic" / "render.sh"
        out_dir = ws.state / "renders" / a.bench
        out_dir.mkdir(parents=True, exist_ok=True)
        pro = sorted((bench / "eda").glob("*.kicad_pro"))
        if len(pro) != 1:
            raise Usage(f"expected one .kicad_pro in {bench / 'eda'}")
        rc, _ = run_tool(ws, ["zsh", str(render), str(pro[0].with_suffix(".kicad_sch")), str(out_dir)], r.log, env=kc)
        pngs = sorted(out_dir.glob("sheet-*.png"))
        r.broken = rc != 0 or not pngs
        if pngs and not r.broken:
            base = viewer.ensure(ws.state, ws.state / "renders")
            if base:
                url = f"{base}/{a.bench}"
                r.findings.append(url + "  (live: refreshes when the sheets are re-rendered)")
                r.data["url"] = url
                r.data["opened"] = False
                if not (a.no_open or os.environ.get("AGENTEDA_NO_OPEN") or viewer.watched(base)):
                    r.data["opened"] = bool(viewer.open_browser(url))
        r.findings += [str(p) for p in pngs]
    if r.broken:
        r.next = "kicad-cli failed; see the log"
    elif a.what == "sheets":
        r.next = "the link is live (a page already open updates itself); Read a PNG only to judge it"
    r.data["paths"] = [f for f in r.findings if not f.startswith("http")]
    return r
