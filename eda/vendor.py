"""File CAD files the engineer chose to give for an import: python -m eda.vendor <Value> <file> [<file> ...]

An import needs none: symbol, footprint and 3D model are drawn from the datasheet (eda.intake fill). Never ask for these files.

Each file is a zip archive or a single CAD file the engineer dragged in, uploaded to a cloud session or left in
~/Downloads. A zip is unpacked into its own new directory docs/vendor/<Value>/<zip name>/ (members with absolute paths
or `..` are refused; nothing is run, the contents are data); any other file is copied into docs/vendor/<Value>/.
A different file already at a destination is a FAIL and nothing is written. Then it reports what `eda.newpart part`
will take from docs/vendor/<Value>/: at most one `.kicad_sym`, one `.kicad_mod` (the one ending -N among several) and
one `.step`/`.stp` (what is not there is drawn), and why it cannot when it cannot (several, or only KiCad 5 `.lib`/`.mod` files, which need a
KiCad 6+ export from the vendor).

One line per input (`<file> | unpacked <n> files -> <dir>` or `copied -> <path>`), one line per kind
(`symbol|footprint|step | OK|FAIL | <file or why>`), then PASS or FAIL. Exit 1 on any FAIL.
"""

import shutil
import sys
import zipfile
from pathlib import Path, PurePosixPath

from .part import ROOT

KINDS = (("symbol", (".kicad_sym",)), ("footprint", (".kicad_mod",)), ("step", (".step", ".stp")))
LEGACY = (".lib", ".mod", ".dcm")


def _safe_members(z):
    """The archive's file members, or raise ValueError naming the first unsafe one."""
    out = []
    for info in z.infolist():
        p = PurePosixPath(info.filename.replace("\\", "/"))
        if p.is_absolute() or ".." in p.parts or (p.parts and p.parts[0].endswith(":")):
            raise ValueError(f"unsafe member path {info.filename!r}")
        if not info.is_dir():
            out.append((info, p))
    return out


def file_inputs(value, paths, root=ROOT):
    """(lines, ok): unpack or copy each input under docs/vendor/<Value>/; writes nothing when any input fails."""
    root = Path(root)
    vend = root / "docs" / "vendor" / value
    plan, lines = [], []  # plan: (kind, src, dest)
    for raw in paths:
        src = Path(raw).expanduser()
        if not src.is_file():
            lines.append(f"{raw} | FAIL not a file")
            continue
        if zipfile.is_zipfile(src):
            dest = vend / src.stem
            try:
                with zipfile.ZipFile(src) as z:
                    members = _safe_members(z)
            except (ValueError, zipfile.BadZipFile) as e:
                lines.append(f"{raw} | FAIL {e}")
                continue
            if dest.exists():
                lines.append(f"{raw} | FAIL {dest.relative_to(root)} already exists")
                continue
            plan.append(("zip", src, dest, len(members)))
        else:
            dest = vend / src.name
            if dest.exists() and dest.read_bytes() != src.read_bytes():
                lines.append(f"{raw} | FAIL {dest.relative_to(root)} already exists with different content")
                continue
            plan.append(("file", src, dest, 1))
    if any(" | FAIL " in ln for ln in lines):
        return lines, False
    for kind, src, dest, n in plan:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if kind == "zip":
            with zipfile.ZipFile(src) as z:
                for info, p in _safe_members(z):
                    out = dest.joinpath(*p.parts)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(z.read(info))
            lines.append(f"{src} | unpacked {n} files -> {dest.relative_to(root)}/")
        else:
            if not dest.exists():
                shutil.copyfile(src, dest)
            lines.append(f"{src} | copied -> {dest.relative_to(root)}")
    return lines, True


def picks(value, root=ROOT):
    """[(kind, status, detail)]: what eda.newpart part will take from docs/vendor/<Value>/ (same rules)."""
    root = Path(root)
    vend = root / "docs" / "vendor" / value
    files = sorted(p for p in vend.rglob("*") if p.is_file()) if vend.is_dir() else []
    out = []
    for kind, suffixes in KINDS:
        found = [p for p in files if p.suffix.lower() in suffixes]
        if kind == "footprint" and len(found) > 1:
            found = [p for p in found if p.stem.endswith("-N")] or found
        if len(found) == 1:
            out.append((kind, "OK", str(found[0].relative_to(root))))
        elif not found:
            legacy = [p.name for p in files if p.suffix.lower() in LEGACY] if kind != "step" else []
            out.append((kind, "OK", "none" + (" (KiCad 5 files are not used: " + ", ".join(legacy[:3]) + ")" if legacy else "")
                        + "; eda.intake fill draws it from the datasheet"))
        else:
            out.append((kind, "FAIL", "several: " + ", ".join(str(p.relative_to(vend)) for p in found)
                        + " (keep the one wanted)"))
    return out


def main(argv=None, root=ROOT):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2:
        print(__doc__)
        return 2
    value, paths = args[0], args[1:]
    lines, ok = file_inputs(value, paths, root)
    for ln in lines:
        print(ln)
    if not ok:
        print(f"FAIL: nothing written to docs/vendor/{value}/")
        return 1
    result = picks(value, root)
    for kind, status, detail in result:
        print(f"{kind} | {status} | {detail}")
    fails = sum(s == "FAIL" for _, s, _ in result)
    print(f"{'FAIL' if fails else 'PASS'}: docs/vendor/{value}/ {'is not' if fails else 'is'} ready for eda.newpart part")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
