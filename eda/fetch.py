"""Get every datasheet PDF a part cites, from its recorded URL: python -m eda.fetch [<Value> ...] [--dry-run]

PDFs are never committed: the URL is where a datasheet lives, and any machine (a cloud session included) downloads
it into the git-ignored docs/datasheets/ when it is missing. A part needs:
  - its main datasheet, `datasheet_file` from `datasheet_url` in [part];
  - each second sheet a cite names in parentheses (`DS p.3 (GCM1555C1H101FA16-01A-EN.pdf), ...`), from the
    part's [sources] table: `"<file>.pdf" = { url = "<url>", sha256 = "<sha256>" }` (sha256 optional).
After a download the file must be a PDF, and its sha256 must match the one recorded: the main datasheet's in the
part's lifecycle.toml (`eda.lc dscheck`), a second sheet's in [sources]. A mismatch keeps the old file (or none),
prints FAIL and leaves the downloaded copy in out/fetch/ for a look: the vendor changed the file, so the cited rows
need a datasheet-change check. With nothing recorded the line says `sha256 not recorded`.

One line per PDF: `<Value> | <file> | present|fetched|FAIL <why>|NEEDS UPLOAD <why> | <url>`, then a count.
NEEDS UPLOAD means no URL is recorded, or the download was refused (the reason is shown: the vendor refuses
automated downloads, or a cloud environment's network allowlist does not name the vendor's host): the engineer gets
that PDF and gives its path to `eda.review attach`, or allows the host. --dry-run downloads nothing. Exit 1 on any FAIL.

--record, after the rows were checked against the PDFs on this machine: records the sha256 of each PDF present
whose sha256 is not recorded yet (the main datasheet through `eda.lc dscheck`, a second sheet into [sources]).
It never replaces a recorded sha256: a changed datasheet is `eda.lc dscheck`'s business.
"""

import hashlib
import re
import shutil
import sys
import urllib.error
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .extract import ds_index as D
from .part import ROOT, find, part_dirs, read_toml, variants_of

SECOND_SHEET_RE = re.compile(r"^DS (?:PDF )?p\.\d+(?:-\d+)? ?\(([^()]+\.pdf)\),")
AGENT = "Mozilla/5.0 (compatible; AgentEDA datasheet fetch)"
TIMEOUT = 30  # seconds without a byte, not for the whole file
TRIES = 3  # some vendor servers drop a connection now and then: try again after 5 s and 10 s
WORKERS = 6  # downloads at a time


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def recorded_main_sha(folder):
    """The datasheet sha256 the part's latest lifecycle revision records ('' when none)."""
    lc = folder / "lifecycle.toml"
    revs = read_toml(lc).get("rev", []) if lc.exists() else []
    return revs[-1].get("datasheet_sha256", "") if revs else ""


def needs(folder):
    """[(file relative to ROOT, url, recorded sha256)] for every PDF the part cites, main datasheet first."""
    data = read_toml(folder / "component.toml")
    info, sources = data["part"], data.get("sources", {})
    out = []
    if info.get("datasheet_file"):
        out.append((info["datasheet_file"], info.get("datasheet_url", ""), recorded_main_sha(folder)))
    cites = [t.get("cite", "") for t in data.get("param", {}).values()]
    cites += [p.get("cite", "") for p in data.get("pin", [])]
    for table in variants_of(folder).values():
        cites += [t.get("cite", "") for t in table.get("param", {}).values()]
    seen = {Path(f).name for f, _, _ in out}
    for name in sorted({m[1] for c in cites if (m := SECOND_SHEET_RE.match(c))} | set(sources)):
        if name in seen:
            continue
        src = sources.get(name, {})
        src = {"url": src} if isinstance(src, str) else src
        out.append((f"docs/datasheets/{name}", src.get("url", ""), src.get("sha256", "")))
    return out


def download(url, dest, tries=None):
    """Download url to dest; None on success, else why. An HTTP error answer is final; a dropped connection is tried
    again (tries in all)."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/pdf,*/*"})
    why = None
    for n in range(tries or TRIES):
        if n:
            time.sleep(5 * n)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r, open(dest, "wb") as f:
                shutil.copyfileobj(r, f)
            return None
        except urllib.error.HTTPError as e:
            return f"HTTP {e.code}"
        except (urllib.error.URLError, OSError) as e:
            why = f"no download ({getattr(e, 'reason', e)})"
            if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
                return why  # a server that goes silent does so again: trying twice more only waits longer
    return why


def fetch_one(value, file, url, want, dry_run, root=ROOT):
    """(status, detail) for one PDF; downloads it when missing."""
    root = Path(root)
    path = root / file
    if not D.check_file(str(path)):
        have = sha256(path)
        if want and have != want:
            return "FAIL", f"present but sha256 {have[:12]} differs from recorded {want[:12]}"
        return "present", "" if want else "sha256 not recorded"
    if not url:
        return "NEEDS UPLOAD", "no URL recorded"
    if dry_run:
        return "missing", "would download"
    tmp = root / "out" / "fetch" / value / Path(file).name
    tmp.parent.mkdir(parents=True, exist_ok=True)
    why = download(url, tmp)
    if why:
        tmp.unlink(missing_ok=True)
        return "NEEDS UPLOAD", f"download refused: {why} (by the vendor, or by this session's network allowlist)"
    bad = D.check_file(str(tmp))
    if bad:
        return "NEEDS UPLOAD", f"the URL did not give a PDF ({bad})"
    have = sha256(tmp)
    if want and have != want:
        return "FAIL", f"downloaded sha256 {have[:12]} differs from recorded {want[:12]} (kept in {tmp.relative_to(root)})"
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(tmp, path)
    return "fetched", "" if want else f"sha256 not recorded ({have[:12]})"


def record(folder, root=ROOT):
    """Record the sha256 of every present PDF of a part that has none recorded; returns the lines to print."""
    from . import lc
    out, root = [], Path(root)
    comp = folder / "component.toml"
    for i, (file, url, want) in enumerate(needs(folder)):
        path = root / file
        if want or D.check_file(str(path)):
            continue
        if i == 0 and file == read_toml(comp)["part"].get("datasheet_file"):
            out.append(lc.dscheck(lc.Item(folder), path))
            continue
        name, have = Path(file).name, sha256(path)
        text = comp.read_text(encoding="utf-8")
        pat = re.compile(r'^("' + re.escape(name) + r'" = \{ url = "[^"]*")( \})$', re.M)
        if not pat.search(text):
            out.append(f"SKIP: {folder.name} {name}: no [sources] line of the form "
                       f'"{name}" = {{ url = "..." }} to record into')
            continue
        comp.write_text(pat.sub(lambda m: f'{m[1]}, sha256 = "{have}"{m[2]}', text, count=1), encoding="utf-8")
        out.append(f"PASS: {folder.name} {name}: sha256 recorded ({have[:12]})")
    return out


def main(argv=None, root=ROOT):
    args = list(sys.argv[1:] if argv is None else argv)
    dry_run, rec = "--dry-run" in args, "--record" in args
    names = [a for a in args if a not in ("--dry-run", "--record")]
    folders = sorted({find(n, root)[0] for n in names}) if names else part_dirs(root)
    if rec:
        for d in folders:
            for line in record(d, root):
                print(line)
        return 0
    counts, jobs = {}, {}
    for d in folders:
        for key in needs(d):
            jobs.setdefault(key, d.name)  # parts sharing one catalog download it once
    by_file = {}
    for key, value in jobs.items():  # two entries for one file run one after the other
        by_file.setdefault(key[0], []).append((key, value))

    def run(entries):
        return [(key, fetch_one(value, *key, dry_run, root)) for key, value in entries]

    with ThreadPoolExecutor(WORKERS) as pool:
        cache = dict(r for rs in pool.map(run, by_file.values()) for r in rs)
    for d in folders:
        for file, url, want in needs(d):
            status, detail = cache[file, url, want]
            counts[status] = counts.get(status, 0) + 1
            print(f"{d.name} | {file} | {status}{' ' + detail if detail else ''} | {url or '-'}")
    print(", ".join(f"{n} {s}" for s, n in sorted(counts.items())) or "no datasheets")
    return 1 if counts.get("FAIL") else 0


if __name__ == "__main__":
    sys.exit(main())
