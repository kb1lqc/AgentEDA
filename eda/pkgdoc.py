"""Get the maker's own package drawing when the datasheet does not print one that the scripts can read.

    python -m eda.pkgdoc find <Value> [--dry-run]
        Checks what the datasheet gives (land pattern, package outline). For what is missing it tries documents of the maker, any maker, in this
        order, until one prints the drawing of exactly this package:
          1. the maker's own list of which drawing a part is in, where a script can ask one (LISTS):
             Texas Instruments: the drawing (DSK0010A) and package document of the part's `mpn`, and other TI parts in the same numbered drawing,
             whose datasheets print it; Infineon: the exact package (PG-TDSON-8-58) and its footprint and outline drawings; Samtec: the print and
             the footprint of the part number; Vishay: the package drawings and pad guidelines of the product; Panasonic: the land pattern
             document of the model;
          2. the addresses learned for this maker (rules/<Manufacturer>.toml, written by `learn`);
          3. the links in the datasheet that lead to the maker's own site, and the PDFs a linked page offers under a drawing's name.
        The document becomes a second sheet of the part: its URL and sha256 go in [sources], and `eda.intake fill` reads the land pattern and the
        body sizes from it, with cites that name the file. A drawing code goes into `package` when that names only the family.
        A drawing that is printed but that no script can read (a picture, an irregular pad) is not missing: the line READ BY EYE names its pages.
        Only when no document prints it does the last line start MISSING. It says what to look for. The lines `named` list what the datasheet
        itself says about where its drawing is.
    python -m eda.pkgdoc list [<Value>...]
        Asks those lists about every part (or these) and compares: SAME (the package the part names), ADDS (the list is more exact), DIFFERS (another
        drawing than the part names: read both before changing anything), LISTED (documents, no package name), NOTHING (the list does not know the
        part), NO ANSWER (the site did not answer), NO LIST (no script can ask this maker). Changes nothing; exit 1 on DIFFERS and NO ANSWER.
    python -m eda.pkgdoc learn <Value> "<URL>"
        Keeps an address for every later part of this maker, after checking that it gives this part's drawing. {mpn}, {value}, {series} and
        {package} (the drawing code, else the first word of `package`) stand for the part's own; {mpn_lc} and so on in lower case. An address
        without them is one document for many parts, such as a maker's land pattern guide.
    python -m eda.pkgdoc file <Value> <pdf or URL> [--url <URL>]
        Files a drawing you found on the maker's site (URL) or the engineer gave (PDF, with --url where it came from, if known) the same way.
        A document that is not a PDF is refused, and so is a site that offers other people's symbols and footprints (Ultra Librarian, SnapEDA
        and others): only the maker's own drawing is a source.

One line per step: `<what> | <state> | <detail>`; exit 1 on FAIL, MISSING and NEEDS UPLOAD (a URL that refuses the download). PDFs go to docs/datasheets/ (never committed).
"""

import html
import json
import re
import shutil
import sys
import time
import urllib.parse
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import fetch
from .extract import ds_index as D
from .extract import land, landdraw, outline
from .intake import rules_file
from .part import ROOT, find, read_toml

DRAWING = re.compile(r"(?i)pack(?!s|et|-e)|footprint|outline|land.?pattern|mechanical|drawing|dimension")
NOT_A_SOURCE = re.compile(r"(?i)ultralibrarian|snapeda|snapmagic|componentsearchengine|samacsys|librarian|easyeda|lcsc|pcblibraries")
HINT = re.compile(r"(?i)(?:package|mechanical|outline|land|footprint|solder(?:ing)?|pcb)\W+(?:\w+\W+){0,3}?(?:drawings?|outlines?|patterns?|information|"
                  r"dimensions?|footprints?|data|layout|recommendations?)")
TITLES = {"land pattern": re.compile(r"(?i)land (?:pattern|dimension|size)|footprint (?:drawing|example|dimension|recommendation)|(?:recommended|suggested) (?:pcb |solder )?"
                                     r"(?:footprint|land|pad|solder(?:ing)? pad|pcb layout)|solder(?:ing)? pad (?:dimension|layout|limit)|pad layout"),
          "package outline": re.compile(r"(?i)^\W*(?:\w+\W+){0,3}?(?:package (?:outlines?|dimensions|drawing)|outline (?:drawing|dimensions)|mechanical (?:data|drawing)|"
                                        r"physical dimensions|dimensions?)\b")}
WHERE = re.compile(r"(?i)https?://\S+|\bwww\.\S+|\b(?:refer to|see|visit|available (?:at|on|from)|go to|contact)\b")
TI = "https://www.ti.com"
TRIES = 3    # datasheets of other parts to look into
PAUSE = 1.0  # s between questions to one site (ti.com/robots.txt: Crawl-delay 1)


def get(url):
    """A page as text."""
    req = urllib.request.Request(url, headers={"User-Agent": fetch.AGENT})
    with urllib.request.urlopen(req, timeout=fetch.TIMEOUT) as r:
        return r.read().decode("utf-8", "replace")


def ti_list(page):
    """[{part, product, family, pins, drawing, document}] of a results page of TI's package list."""
    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", page[max(page.find('id="resultspage"'), 0):], re.S):
        part = re.search(r'/product/([\w-]+)"\s*>\s*([^<\s]+)', row)
        pack = re.search(r">\s*([A-Z]+)\|(\d+)\s*<", row)
        if part and pack:
            code, doc = re.search(r"/([A-Z]{1,4}\d{4}[A-Z])\.stp", row), re.search(r"/lit/pdf/(\w+)", row)
            out.append({"product": part[1], "part": html.unescape(part[2]), "family": pack[1], "pins": int(pack[2]),
                        "drawing": code and code[1], "document": doc and doc[1]})
    return out


def ti(part, page=get, pause=PAUSE):
    """(drawing code or "", [(file name, URL)], why) from TI's package list for a part's orderable number."""
    ask = lambda **q: ti_list(page(f"{TI}/packaging/docs/searchproductbypackage.tsp?{urllib.parse.urlencode({**q, 'results': 'results'})}"))  # noqa: E731
    mine = [r for r in ask(orderablePartNumber=part["mpn"]) if r["part"] == part["mpn"]]
    if len(mine) != 1:
        return "", [], f"TI's package list has {len(mine) or 'no'} line{'s' * bool(mine)} for {part['mpn']}: a part it leaves out, or `mpn` is not the exact orderable number"
    me = mine[0]
    docs = [(f"{me['document'].lower()}.pdf", f"{TI}/lit/pdf/{me['document']}")] if me["document"] else []
    if not me["drawing"]:
        return "", docs, f"{me['family']}, {me['pins']} pins; the list names no drawing"
    time.sleep(pause)
    same = [r["product"].lower() for r in ask(packageDesignator=me["family"], pinCount=me["pins"])
            if r["drawing"] == me["drawing"] and r["product"] != me["product"]]
    docs += [(f"{p}.pdf", f"{TI}/lit/ds/symlink/{p}.pdf") for p in list(dict.fromkeys(same))[:TRIES]]
    return me["drawing"], docs, f"{part['mpn']} is in drawing {me['drawing']}, package document {me['document'] or '-'}"


def kinds(label):
    """What a maker's own label says a document shows."""
    return {k for k, words in (("land pattern", r"(?i)footprint|\bpads?\b|land.?pattern"), ("package outline", r"(?i)outline|package (?:drawing|info)|\bprint\b"))
            if re.search(words, label)}


def there(page, url):
    """A page, or "" when the site says there is none (404)."""
    try:
        return page(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return ""
        raise


def infineon(part, page=get, pause=PAUSE):
    """The product page names the exact package; the package's page names its document list, with the footprint and the outline."""
    home = "https://www.infineon.com"
    seen = there(page, f"{home}/part/{urllib.parse.quote(part['mpn'])}")
    tag = next((t for t in re.findall(r"<a\b[^>]*>", seen) if 'data-package-flag="true"' in t), "")
    code = (re.search(r'href="/package/([\w-]+)"', tag) or ["", ""])[1]
    said = f"{part['mpn']} is in package {code}"
    if not code:
        code, said = exact(part.get("package", "")), f"Infineon's site names no numbered package for {part['mpn']}"
        if not code:
            return "", [], said
        said += f"; its datasheet names {code}"
    time.sleep(pause)
    api = re.search(r'"(/dataApi/en/package\.product-document\.en\.json[^"]*)"', html.unescape(there(page, f"{home}/package/{code}")))
    docs = []
    if api:
        time.sleep(pause)
        held = json.loads(page(home + api[1]))["documents"]["data"]["getDocumentDetails"]["content"]
        for d in held or []:
            what = kinds(d["documentDisplayName"].replace("_", " "))
            if what and d["assetExtension"] == "pdf" and d["confidentialityLevel"] == "Public":
                docs.append((file_name(d["assetDmPath"]), d["assetDmPath"], what))
    return code if docs or not said.startswith("Infineon's") else "", docs, f"{said}, {len(docs)} drawings there"


def samtec(part, page=get, pause=PAUSE):
    """The product page's part-specific documents: the print and the footprint of this part number."""
    seen = there(page, f"https://www.samtec.com/products/{urllib.parse.quote(part['mpn'].lower())}")
    docs = []
    for tag, label in re.findall(r"(<a\b[^>]*\bdoc-button\b[^>]*>)(.*?)</a>", seen, re.S):
        url, what = html.unescape((re.search(r'href="([^"]+)"', tag) or ["", ""])[1]), kinds(re.sub(r"<[^>]+>", " ", label))
        if what and ".pdf" in url.lower():
            docs.append((file_name(url), url, what))
    return "", docs, f"{len(docs)} drawings of {part['mpn']}" if docs else f"Samtec's site names no drawing for {part['mpn']}"


def vishay(part, page=get, pause=PAUSE):
    """The product page (its number is the datasheet's) lists package drawings and pad guidelines."""
    number = re.search(r"vishay\.com/(?:docs/|doc\?)(\d+)", part.get("datasheet_url", ""))
    if not number:
        return "", [], "the datasheet_url has no Vishay document number"
    seen = there(page, f"https://www.vishay.com/en/product/{number[1]}/")
    docs = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", seen, re.S):
        cells = [" ".join(re.sub(r"<[^>]+>", " ", c).split()) for c in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)]
        to = re.search(r'href="(/docs/[^"]+\.pdf)"', row)
        if to and cells and re.match(r"(?i)package drawing|pad guideline", cells[0]) and kinds(" ".join(cells[:3])):
            docs.append((file_name(to[1]), "https://www.vishay.com" + to[1], kinds(" ".join(cells[:3]))))
    docs = list({d[1]: d for d in docs}.values())
    return "", docs, f"product {number[1]} lists {len(docs)} package drawings or pad guidelines" if seen else f"Vishay has no page for product {number[1]}"


def panasonic(part, page=get, pause=PAUSE):
    """The site search leads to the model's page, which offers its land pattern document."""
    ask = f"https://industrial.panasonic.com/ww/search?keyword={urllib.parse.quote(part['mpn'])}"
    to = re.search(rf'href="(https://industrial\.panasonic\.com/ww/products/[^"]*/models/{re.escape(part["mpn"])})"', page(ask))
    if not to:
        return "", [], f"Panasonic's search has no model {part['mpn']}"
    time.sleep(pause)
    docs = []
    for url, label in re.findall(r'<a\b[^>]*?href="([^"]+\.pdf)"[^>]*>(.*?)</a>', there(page, to[1]), re.S):
        if what := kinds(re.sub(r"<[^>]+>", " ", label)):
            docs.append((file_name(url), html.unescape(url), what))
    docs = list({d[1]: d for d in docs}.values())
    return "", docs, f"the page of {part['mpn']} offers {len(docs)} drawings"


# makers whose site tells a script which drawing a part is in, by the start of `manufacturer`: (part with its mpn) -> (code or "", documents, why);
# a document is (file name, URL) or, where the maker says what it shows, (file name, URL, kinds)
LISTS = {"Texas Instruments": ti, "Infineon": infineon, "Samtec": samtec, "Vishay": vishay, "Panasonic": panasonic}


def asker(maker, lists=None):
    return next((f for k, f in (LISTS if lists is None else lists).items() if maker.startswith(k)), None)


def orderable(folder, part, root=ROOT):
    """The part's orderable number; a family's or series' first one."""
    if part.get("mpn"):
        return part["mpn"]
    f = folder / "variants.toml"
    first = next((v["mpn"] for v in read_toml(f).get("variant", {}).values() if v.get("mpn")), "") if f.is_file() else ""
    used = root / "parts" / "series_used.toml"
    if first or not used.is_file():
        return first
    name = f"{folder.parent.name}/{folder.name}"
    return next((p["pn"] for p in read_toml(used).get("part") or [] if p["series"] == name), "")


def site(url):
    """The last two parts of a host name: 'ti.com'."""
    return ".".join((urllib.parse.urlparse(url).hostname or "").lower().split(".")[-2:])


def own_site(part, url):
    """True when a URL is on the maker's own site: the one its datasheet came from, or a host with the maker's name in it."""
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    words = [w.lower() for w in re.findall(r"[A-Za-z]{4,}", part.get("manufacturer", ""))]
    return bool(host) and not NOT_A_SOURCE.search(url) and (site(url) == site(part.get("datasheet_url", "")) or any(w in host for w in words))


def file_name(url):
    at = urllib.parse.urlparse(url)
    last = urllib.parse.unquote(at.path).rstrip("/").rsplit("/", 1)[-1] or "drawing"
    name = re.sub(r"[^A-Za-z0-9_.+-]", "_", last if re.search(r"\d", last) or not at.query else f"{last}_{at.query}"[:60])
    return name if name.lower().endswith(".pdf") else name + ".pdf"


def fill_in(url, part, code=""):
    """A learned address with the part's own words in it, or "" when the part has none for a place in it."""
    words = {"mpn": part.get("mpn", ""), "value": part.get("value", ""), "series": part.get("series", ""),
             "package": code or (re.findall(r"[A-Za-z0-9-]+", part.get("package", "")) or [""])[0]}
    words.update({f"{k}_lc": v.lower() for k, v in list(words.items())})
    need = re.findall(r"\{(\w+)\}", url)
    if any(not words.get(k) for k in need):
        return ""
    return re.sub(r"\{(\w+)\}", lambda m: urllib.parse.quote(words[m[1]]), url)


def learned(maker, root=ROOT):
    f = rules_file(maker, root)
    return [d["url"] for d in read_toml(f).get("drawing") or []] if f.is_file() else []


def from_links(part, pdf, page=get, pause=PAUSE):
    """[(file name, URL)] of the documents the datasheet's own links lead to on the maker's site: the PDF itself, or the PDFs a linked page offers
    under a drawing's name."""
    text = D.run(["pdftotext", "-layout", str(pdf), "-"])[1]
    urls = [ln.split(None, 2)[2] for ln in D.run(["pdfinfo", "-url", str(pdf)])[1].splitlines()[1:] if len(ln.split(None, 2)) == 3]
    for ln in text.split("\n"):                            # an address printed without a link counts when its line speaks of a drawing
        urls += [u if u.startswith("http") else "https://" + u for u in re.findall(r"(?:https?://|\bwww\.)[^\s,;)]+", ln) if HINT.search(ln)]
    urls = [u.rstrip(".") for u in dict.fromkeys(urls) if own_site(part, u) and (DRAWING.search(urllib.parse.urlparse(u).path) or HINT.search(
        next((ln for ln in text.split("\n") if u.split("//")[-1] in ln), "")))]
    out = []
    for u in list(dict.fromkeys(urls))[:TRIES]:
        if u.lower().split("?")[0].endswith(".pdf"):
            out.append((file_name(u), u))
            continue
        time.sleep(pause)
        try:
            seen = page(u)
        except (OSError, ValueError):
            continue
        if seen.startswith("%PDF"):
            out.append((file_name(u), u))
        for href, label in re.findall(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', seen, re.S)[:2000]:
            to = urllib.parse.urljoin(u, html.unescape(href))
            if ".pdf" in to.lower() and own_site(part, to) and DRAWING.search(to + " " + re.sub(r"<[^>]+>", " ", label)):
                out.append((file_name(to), to))
    return list(dict.fromkeys(out))[:2 * TRIES]


def about(part, pdf):
    """True when a document names this package or part: words with a digit, or codes in capitals."""
    text = re.sub(r"\s+", " ", D.run(["pdftotext", "-layout", str(pdf), "-"])[1]).upper()
    words = {w.upper() for w in re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", part.get("package", "").split(",")[0])
             if len(w) > 2 and (re.search(r"\d", w) or w.isupper())}
    words |= {part[k].upper() for k in ("mpn", "value", "series") if part.get(k)}
    words |= set(re.findall(r"^[A-Z]{4,}", part.get("mpn", "")))   # a family's name, as in FTSH-105-01
    return any(re.search(rf"(?<![A-Z0-9]){re.escape(w)}", text) for w in words)


def gives(data, pdf, code=""):
    """{"land pattern", "package outline"} that the scripts can read in a PDF for this part's package (code: the exact drawing)."""
    part = {**data["part"], "package": code or data["part"].get("package", "")}
    got = set()
    # a drawing's own code must be this one: a sheet with a single other drawing is no source
    named = lambda found: any(d["code"] == code for d in found)  # noqa: E731
    if (not code or named(land.drawings(str(pdf)))) and land.from_sheet({**data, "part": part, "land": None, "param": {}}, str(pdf))[1]:
        got.add("land pattern")
    o = outline.choose(outline.outlines(str(pdf)), part["package"])[0]
    if o and (not code or o["code"] == code) and ("table" in o or o["sizes"]):
        got.add("package outline")
    return got


def printed(pdf, code=""):
    """{"land pattern" | "package outline": [PDF pages]} that print such a drawing, readable by a script or not."""
    lands = [d for d in land.drawings(str(pdf)) if not code or d["code"] == code]
    shapes = [o for o in outline.outlines(str(pdf)) if not code or o["code"] == code]
    out = {"land pattern": [d["page"] for d in lands], "package outline": [o["page"] for o in shapes]}
    for n, page in enumerate([] if code else D.run(["pdftotext", "-layout", str(pdf), "-"])[1].split("\f"), 1):
        titles = [t for ln in page.split("\n") for t in re.split(r"\s{3,}", ln.strip()) if len(t.split()) < 9 and not re.search(r"(?:\. ?){5}|https?:|www\.|,", t)]
        for k, words in TITLES.items():
            if n not in out[k] and (k == "land pattern" or not shapes) and any(words.search(t) or k == "land pattern" and landdraw.TITLE.search(t) for t in titles):
                out[k].append(n)
    return {k: v for k, v in out.items() if v}


def named(pdf):
    """[text] of the lines and links of a datasheet that say where a package drawing is."""
    out = []
    text = D.run(["pdftotext", "-layout", str(pdf), "-"])[1]
    for n, page in enumerate(text.split("\f"), 1):
        lines = [" ".join(ln.split()) for ln in page.split("\n")]
        for a, b in zip(lines, lines[1:] + [""]):
            if HINT.search(a) and WHERE.search(f"{a} {b}") and not re.search(r"(?:\. ?){5}", a):
                out.append(f"PDF p.{n}: {a} {b}"[:220].strip())
    links = [(ln.split(None, 2) + ["", ""])[:3] for ln in D.run(["pdfinfo", "-url", str(pdf)])[1].splitlines()[1:]]
    links = [(n, url) for n, _, url in links if url.startswith("http") and not NOT_A_SOURCE.search(url)]
    drawing = re.compile(r"(?i)pack|footprint|outline|land.?pattern|mechanical|drawing")
    out += [f"PDF p.{n}: link {url}" for n, url in sorted(links, key=lambda x: not drawing.search(x[1]))[:6]]
    return list(dict.fromkeys(out))[:12]


def record(toml, name, url, sha):
    """Add the [sources] line of a second sheet to component.toml (never changes one that is there)."""
    text = toml.read_text(encoding="utf-8")
    line = f'"{name}" = {{ url = "{url}", sha256 = "{sha}" }}\n'
    if name in (read_toml(toml).get("sources") or {}):
        return
    if re.search(r"(?m)^\[sources\][^\n]*\n", text):
        text = re.sub(r"(?m)^\[sources\][^\n]*\n", lambda m: m[0] + line, text, count=1)
    else:
        text = text.rstrip("\n") + "\n\n[sources]\n" + line
    toml.write_text(text, encoding="utf-8")


def keep(folder, pdf, name, url, root=ROOT):
    """'' after filing a PDF as docs/datasheets/<name> with its [sources] line, else why not."""
    dest, sha = root / "docs" / "datasheets" / name, fetch.sha256(pdf)
    held = (read_toml(folder / "component.toml").get("sources") or {}).get(name)
    if isinstance(held, dict) and held.get("sha256", sha) != sha:
        return f"{name} is recorded with another sha256: the maker changed it (eda.lc dscheck)"
    if dest.exists() and fetch.sha256(dest) != sha:
        return f"docs/datasheets/{name} is there with other content"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        shutil.copyfile(pdf, dest)
    record(folder / "component.toml", name, url, sha)
    return ""


def exact(package):
    """The numbered drawing a `package` names ('DSK0010A', 'PG-TDSON-8-58'), or ""."""
    return (land.CODE.search(package) or re.search(r"\b(PG(?:-[A-Z0-9]+)+-\d+-\d+)\b", package) or ["", ""])[1]


def with_code(text, code):
    """component.toml text whose `package` names the exact drawing: the family's own word becomes the code, else it is added."""
    m = re.search(r'(?m)^package\s*=\s*"([^"]*)"', text)
    if not m or exact(m[1]):
        return text
    family = code.rsplit("-", 1)[0] if "-" in code else re.match("[A-Z]+", code)[0]
    new, hit = re.subn(rf"(?<![\w-]){re.escape(family)}(?![\w-])", code, m[1], count=1)
    return text[:m.start(1)] + (new if hit else f"{m[1]} ({code})".strip()) + text[m.end(1):]


def compare(folder, root=ROOT, lists=None):
    """'<Value> | <state> | <detail>' of `list` for one part."""
    part = read_toml(folder / "component.toml")["part"]
    ask, mpn = asker(part.get("manufacturer", ""), lists), orderable(folder, part, root)
    if not ask or not mpn:
        return f"{folder.name} | {'NOTHING | no orderable number' if ask else 'NO LIST | ' + (part.get('manufacturer') or 'no manufacturer')}"
    try:
        code, docs, why = ask({**part, "mpn": mpn})
    except (OSError, ValueError, KeyError, TypeError) as e:
        return f"{folder.name} | NO ANSWER | {e}"
    mine = exact(part.get("package", ""))
    state = ("SAME" if code == mine else "DIFFERS" if mine else "ADDS") if code else "LISTED" if docs else "NOTHING"
    return f"{folder.name} | {state} | {'the part names ' + mine + '; ' if state == 'DIFFERS' else ''}{why}" + "".join(f" | {d[1]}" for d in docs if len(d) > 2)


def compare_all(values=(), root=ROOT, lists=None, pause=PAUSE):
    """`list` for every part or these: one site at a time gets one question at a time, different sites side by side."""
    folders = [find(v, root)[0] for v in values] or [f.parent for f in sorted((root / "parts").glob("*/*/component.toml"))]
    groups = {}
    for f in folders:
        groups.setdefault(asker(read_toml(f / "component.toml")["part"].get("manufacturer", ""), lists), []).append(f)

    def run(item):
        out = []
        for f in item[1]:
            out.append(compare(f, root, lists))
            time.sleep(pause if item[0] else 0)
        return out
    with ThreadPoolExecutor(len(groups) or 1) as pool:
        return [line for lines in pool.map(run, groups.items()) for line in lines]


def look(value, dry=False, root=ROOT, lists=None, download=fetch.download, page=get, pause=PAUSE):
    """(lines, done) of `find`."""
    folder = find(value, root)[0]
    data = read_toml(folder / "component.toml")
    part, lines = data["part"], []
    pdf = root / part.get("datasheet_file", "-")
    if D.check_file(str(pdf)):
        return [f"datasheet | FAIL | {part.get('datasheet_file') or 'no datasheet_file'} is not here (eda.fetch)"], False
    if not part.get("package"):
        return ["package | FAIL | set `package` first"], False
    wanted = {"land pattern", "package outline"}
    have = {k for k, there in (("land pattern", data.get("land")), ("package outline", (data.get("model") or {}).get("draw"))) if there}
    if have == wanted:
        return ["part | OK | its land pattern and body rows are there"], True
    have |= gives(data, pdf)
    lines.append(f"datasheet | {'OK' if have == wanted else 'scripts cannot read the ' + ' and the '.join(sorted(wanted - have))} | {part['datasheet_file']}")
    for name in data.get("sources", {}):
        f = root / "docs" / "datasheets" / name
        if have != wanted and f.is_file() and (more := gives(data, f) - have):
            have |= more
            lines.append(f"second sheet | OK | {name} gives the {' and '.join(sorted(more))}")
    if have == wanted:
        return lines, True
    maker, code, docs = part.get("manufacturer", ""), "", []
    ask, mpn = asker(maker, lists), orderable(folder, part, root)
    if ask and mpn:
        try:
            code, docs, why = ask({**part, "mpn": mpn})
        except (OSError, ValueError, KeyError, TypeError) as e:
            why = f"the maker's site did not answer ({e})"
        lines.append(f"maker's package list | {'OK' if docs else 'NOTHING'} | {why}")
        if code and not dry:
            toml = folder / "component.toml"
            old = toml.read_text(encoding="utf-8")
            if (new := with_code(old, code)) != old:
                toml.write_text(new, encoding="utf-8")
                data = read_toml(toml)
                lines.append(f"package | OK | now \"{data['part']['package']}\"")
                code = code if land.CODE.fullmatch(code) else ""
                have |= gives(data, pdf, code)             # the datasheet may hold several drawings: now one of them is named
    code = code if land.CODE.fullmatch(code) else ""       # only TI prints the code in the title of each drawing
    known = [(file_name(u), u) for t in learned(maker, root) if (u := fill_in(t, part, code))]
    linked = [] if have == wanted else from_links(part, pdf, page, pause)
    lines.append(f"other places | {len(known) + len(linked)} | {len(known)} learned for {maker or '?'}, {len(linked)} from the datasheet's links to the maker's site")
    docs = [*docs, *known, *linked]
    eyes = {k: (part["datasheet_file"], p) for k, p in printed(pdf, code).items()}
    spare = {}                                             # documents that print the drawing in a form no script reads
    for name, url, *says in docs:                          # says: what the maker's list calls it
        if have == wanted:
            break
        if says and not says[0] - have:
            continue
        tmp = root / "out" / "pkgdoc" / folder.name / name
        tmp.parent.mkdir(parents=True, exist_ok=True)
        time.sleep(pause)
        why = download(url, tmp) or D.check_file(str(tmp))
        if not why and not code and not says and not about(part, tmp):
            why = "names neither this package nor this part"
        more = set() if why else gives(data, tmp, code) - have
        shows = {} if why else {**{k: [1] for k in (says[0] if says else ())}, **printed(tmp, code)}
        for k in shows:
            spare.setdefault(k, (name, url, tmp, shows[k]))
        if more and not dry:
            why = keep(folder, tmp, name, url, root)
            more = set() if why else more
        have |= more
        state = ("WOULD FILE" if dry else "FILED") if more else "NO"
        lines.append(f"{name} | {state} | {'gives the ' + ' and '.join(sorted(more)) if more else why or 'no readable drawing of this package'} | {url}")
    for k in sorted((wanted - have - eyes.keys()) & spare.keys()):
        name, url, tmp, pages = spare[k]
        if not dry and (why := keep(folder, tmp, name, url, root)):
            lines.append(f"{name} | FAIL | {why}")
            continue
        eyes[k] = (f"docs/datasheets/{name}", pages)
    for k in sorted((wanted - have) & eyes.keys()):
        lines.append(f"{k} | READ BY EYE | {eyes[k][0]} PDF p.{', '.join(map(str, eyes[k][1][:6]))}: no script reads this drawing; write its rows from the page image")
    have |= eyes.keys()
    if have >= wanted:
        return lines, True
    lines += [f"named | READ | {h}" for h in named(pdf)]
    lines.append(f"MISSING | {maker}'s own drawing of package {code or part['package']} with the {' and the '.join(sorted(wanted - have))} "
                 f"(for {part.get('mpn') or value}) | no page title of the datasheet names it: look at its drawing pages, then search the maker's own site (`eda.pkgdoc file` what you find, "
                 f"`learn` its address), and only then ask the engineer for exactly this PDF")
    return lines, False


def file(value, given, url="", root=ROOT, download=fetch.download):
    """(lines, done) of `file`."""
    folder = find(value, root)[0]
    data = read_toml(folder / "component.toml")
    web = re.match(r"https?://", given)
    url = given if web else url
    if NOT_A_SOURCE.search(url) or NOT_A_SOURCE.search(given):
        return [f"{given} | FAIL | not the maker's drawing: only the maker's own document is a source"], False
    if web and not own_site(data["part"], url):
        return [f"{url} | FAIL | not on {data['part'].get('manufacturer') or 'the maker'}'s own site: a copy elsewhere needs the engineer's word (download it, then `file` the PDF)"], False
    name = file_name(url) if web else file_name(urllib.parse.quote(Path(given).name))
    pdf = Path(given).expanduser()
    if web:
        pdf = root / "out" / "pkgdoc" / folder.name / name
        pdf.parent.mkdir(parents=True, exist_ok=True)
        if why := download(url, pdf):
            return [f"{url} | NEEDS UPLOAD | {why}: ask the engineer for this PDF"], False
    if why := D.check_file(str(pdf)):
        return [f"{given} | FAIL | {why}"], False
    if why := keep(folder, pdf, name, url, root):
        return [f"{name} | FAIL | {why}"], False
    more = gives(data, pdf)
    pages = [str(p) for p in sorted({p for ps in printed(pdf).values() for p in ps})]
    return [f"{name} | FILED | " + (f"scripts read the {' and '.join(sorted(more))}: run eda.intake fill" if more else
            "no script reads its drawing: read it from the page image" + (f" (PDF p.{', '.join(pages[:6])})" if pages else "")) +
            f", cite it as DS p.<n> ({name}), ... | {url or 'no URL recorded'}"], True


def learn(value, url, root=ROOT, download=fetch.download):
    """(lines, done) of `learn`."""
    data = read_toml(find(value, root)[0] / "component.toml")
    part = data["part"]
    maker, mine = part.get("manufacturer", ""), fill_in(url, part, (land.CODE.search(part.get("package", "")) or [""])[0])
    if re.search(r'["\\\s]', url):
        return [f"{url} | FAIL | not an address"], False
    if not maker or not mine:
        return [f"{url} | FAIL | the part has no {'manufacturer' if not maker else 'word for a place in this address'}"], False
    if not own_site(part, mine):
        return [f"{mine} | FAIL | not on {maker}'s own site"], False
    if url in learned(maker, root):
        return [f"{url} | OK | known for {maker}"], True
    tmp = root / "out" / "pkgdoc" / part["value"] / file_name(mine)
    tmp.parent.mkdir(parents=True, exist_ok=True)
    why = download(mine, tmp) or D.check_file(str(tmp)) or ("" if about(part, tmp) else "names neither this package nor this part") or \
        ("" if gives(data, tmp) or printed(tmp) else "prints no package drawing")
    if why:
        return [f"{mine} | FAIL | {why}: not kept"], False
    f = rules_file(maker, root)
    f.parent.mkdir(exist_ok=True)
    head = "" if f.is_file() else f"# What {maker} datasheets print that a script cannot know. Written by eda.intake rule and eda.pkgdoc learn.\n"
    with f.open("a", encoding="utf-8") as fh:
        fh.write(f'{head}\n[[drawing]]\nurl = "{url}"\nseen = "{value}"\n')
    return [f"{url} | LEARNED | {f.relative_to(root)}: tried for every later part of {maker}"], True


def main(argv=None, root=ROOT):
    args = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    url = ""
    if "--url" in args[:-1]:
        i = args.index("--url")
        url = args[i + 1]
        del args[i:i + 2]
    if args[:1] == ["list"] and not dry:
        lines = compare_all(args[1:], root)
        done = not any(" | DIFFERS | " in ln or " | NO ANSWER | " in ln for ln in lines)
    elif args[:1] == ["find"] and len(args) == 2:
        lines, done = look(args[1], dry, root)
    elif args[:1] == ["file"] and len(args) == 3 and not dry:
        lines, done = file(args[1], args[2], url, root)
    elif args[:1] == ["learn"] and len(args) == 3 and not dry:
        lines, done = learn(args[1], args[2], root)
    else:
        print(__doc__)
        return 2
    print("\n".join(lines))
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
