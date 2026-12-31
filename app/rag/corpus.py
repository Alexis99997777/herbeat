"""Collect the guidelines and cut them into citable chunks.

Only published versions listed in sources.json are fetched, from the publisher or
NCBI's E-utilities. A site that refuses automated access is never worked around:
get the document yourself, check its licence, and use `add_local()`.

The text goes to data/guidelines/ (git-ignored): several publishers allow text
mining but not redistribution."""
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE.parents[1] / "data" / "guidelines"
EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&rettype=xml&id="

MAX_WORDS = 200      # about 300 tokens; the embedder and reranker both cut off at 512
MAX_ROW_WORDS = 60   # a longer table row is split into its cells; short neighbouring rows are put together up to this
REGISTRY = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
SOURCES = {s["id"]: s for s in REGISTRY["indexed"]}


REF = "\x00"   # stands where a reference number was, so that "BP.43,44–46" loses exactly that and no real comma


def clean(text: str) -> str:
    text = re.sub(rf"\s*{REF}(\s*[,–-]?\s*{REF})*", "", text)
    text = re.sub(r"\s*[(\[]\s*[)\]]", "", text)   # brackets that held only references
    text = re.sub(r"\s+", " ", text.replace("\u200b", "").replace("\xad", "")).strip()
    return re.sub(r"\s+([,.;:)])", r"\1", text)


# ---------- parsers: raw bytes -> [{"section": [...], "kind": "p"|"table"|"condition", "text": ...}] ----------
def parse_jats(raw: bytes) -> list[dict]:
    root = ET.fromstring(raw)
    if root.find(".//body") is None:
        raise ValueError("PMC returned no full text for this article (the publisher does not allow it)")

    def text(el) -> str:
        out = [el.text or ""]
        for c in el:
            if c.tag == "xref" and c.get("ref-type") == "bibr":
                out.append(REF)
            elif c.tag not in ("table-wrap", "fig"):
                out.append(text(c))
            out.append(c.tail or "")
        return "".join(out) + (" " if el.tag in ("p", "title", "list-item", "break") else "")

    blocks = []

    def walk(sec, path):
        t = sec.find("title")
        path = path + [clean(text(t))] if t is not None else path
        for c in sec:
            if c.tag == "sec":
                walk(c, path)
            elif c.tag in ("p", "list"):
                blocks.append({"section": path, "kind": "p", "text": clean(text(c))})

    body = root.find(".//body")
    for c in body:
        if c.tag == "sec":
            walk(c, [])
        elif c.tag == "p":
            blocks.append({"section": ["Preamble"], "kind": "p", "text": clean(text(c))})
    for tw in root.iter("table-wrap"):
        label = clean(" ".join(text(e) for e in (tw.find("label"), tw.find("caption")) if e is not None))
        head = [[clean(text(c)) for c in tr] for tr in tw.iterfind(".//thead/tr")]
        rows = [[clean(text(c)) for c in tr] for tr in tw.iterfind(".//tbody/tr")]
        if head and head[-1][0].lower().startswith(("writing group", "reviewer")):
            continue   # conflict-of-interest tables
        blocks += table_blocks(label, head[-1] if head else [], rows)
    return [b for b in blocks if b["text"]]


def table_blocks(label: str, header: list[str], rows: list[list[str]]) -> list[dict]:
    """One block per row; a wide row gives one block per cell, each with its row and column name,
    so that "HDP / lactation" can be found and cited on its own."""
    if any(len(h.split()) > 12 for h in header):   # a sentence, not a column name
        header, rows = [], [header] + rows
    out = []
    for r in rows:
        name = r[0]
        cells = [(header[i] if i < len(header) else "", v) for i, v in enumerate(r)][1:]
        parts = [f"{h}: {v}" if h else v for h, v in cells if v]
        if not parts:
            parts, name = [name], ""
        if len(" ".join(parts).split()) <= MAX_ROW_WORDS:
            parts = [" | ".join(parts)]
        out += [{"section": [label], "kind": "table", "text": f"{name} — {p}" if name else p} for p in parts]
    return out


class _Html(HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "noscript", "button", "form", "svg"}
    BLOCK = {"p", "li", "h1", "h2", "h3", "h4", "h5", "td", "th", "tr", "div", "dt", "dd", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.events, self.buf, self.skip, self.sup, self.row, self.level = [], [], 0, None, None, None

    def flush(self):
        t = clean("".join(self.buf))
        self.buf = []
        if t:
            self.events.append((self.level or "p", t))

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "sup":
            self.sup = []
        elif tag == "tr":
            self.flush(); self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.buf = []
        elif self.row is None and tag in self.BLOCK:
            self.flush()
            self.level = tag if re.fullmatch(r"h[1-5]", tag) else None
        elif tag in self.BLOCK or tag == "br":
            self.buf.append(" ")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "sup" and self.sup is not None:
            s = "".join(self.sup); self.sup = None
            # keep the 2 in m², drop reference numbers
            unit = s.strip() == "2" and "".join(self.buf).rstrip().endswith("m")
            self.buf.append("²" if unit else REF)
        elif tag in ("td", "th") and self.row is not None:
            self.row.append(clean("".join(self.buf))); self.buf = []
        elif tag == "tr" and self.row is not None:
            if any(self.row):
                self.events.append(("tr", self.row))
            self.row = None
        elif self.row is None and tag in self.BLOCK:
            self.flush(); self.level = None

    def handle_data(self, data):
        if self.skip:
            return
        (self.sup if self.sup is not None else self.buf).append(data)


def parse_html(raw: bytes, start: str, stop: list[str], condition_table: bool = False) -> list[dict]:
    p = _Html(); p.feed(raw.decode("utf-8", "replace")); p.close(); p.flush()
    is_heading = lambda k: k[0] == "h" and k[1:].isdigit()
    begin = next((i for i, (k, t) in enumerate(p.events) if is_heading(k) and start.lower() in t.lower()), None)
    if begin is None:
        raise ValueError(f"heading {start!r} not found: the page layout changed, check it before trusting the text")
    blocks, path, table = [], {}, []

    def close_table():
        if table:
            sec = [path[k] for k in sorted(path)]
            blocks.extend(condition_blocks(sec, table) if condition_table
                          else table_blocks(sec[-1] if sec else "Table", table[0], table[1:]))
            table.clear()

    for kind, t in p.events[begin:]:
        if kind == "tr":
            table.append(t); continue
        close_table()
        if any(t.lower().startswith(s.lower()) for s in stop):
            break
        if is_heading(kind):
            lvl = int(kind[1])
            path = {k: v for k, v in path.items() if k < lvl} | {lvl: t}
        else:
            blocks.append({"section": [path[k] for k in sorted(path)], "kind": "p", "text": t})
    close_table()
    return blocks


def condition_blocks(section: list[str], rows: list[list[str]]) -> list[dict]:
    """US MEC layout: a condition row, then lettered sub-conditions with a category (1-4).
    One block per condition, so a category is never separated from the condition it belongs to."""
    out, cur = [], None
    for r in rows:
        name = r[0]
        category = next((c for c in r[1:] if re.fullmatch(r"[1-4](/[1-4])?\*?", c)), "")
        notes = [c for c in r[1:] if len(c.split()) > 3]
        if not re.match(r"([a-z]|[ivx]+)\. ", name) or cur is None:
            cur = {"name": name, "lines": [f"category {category}"] if category else [], "notes": notes}
            out.append(cur)
        else:
            cur["lines"].append(f"{name}: category {category}" if category else f"{name}:")
            cur["notes"] += notes
    blocks = []
    for c in out:
        if c["lines"]:
            blocks.append({"section": section, "kind": "condition", "text": f"{c['name']} — " + "; ".join(c["lines"]).replace(":;", ":")})
        blocks += [{"section": section + [c["name"][:80]], "kind": "p", "text": n} for n in c["notes"]]
    return blocks


# ---------- fetch ----------
def _parse(src: dict, raw: bytes) -> list[dict]:
    f = src["fetch"]
    if f["kind"] == "pmc":
        return parse_jats(raw)
    return parse_html(raw, f["start"], f["stop"], f.get("condition_table", False))


def _save(src: dict, raw: bytes, blocks: list[dict], **extra) -> dict:
    DATA.mkdir(parents=True, exist_ok=True)
    doc = {k: src.get(k) for k in ("id", "short", "title", "issuer", "type", "version", "published", "doi", "url")}
    doc |= {"retrieved": date.today().isoformat(), "sha256": hashlib.sha256(raw).hexdigest(), "blocks": blocks, **extra}
    (DATA / f"{src['id']}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return doc


def fetch_one(src: dict) -> dict:
    f = src["fetch"]
    url = EFETCH + f["pmcid"] if f["kind"] == "pmc" else src["url"]
    req = urllib.request.Request(url, headers={"User-Agent": "guideline-corpus-builder/1.0", "Accept": "*/*"})
    for wait in (2, 5, None):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or wait is None:
                raise
            time.sleep(wait)
    return _save(src, raw, _parse(src, raw))


def fetch_all(ids: list[str] | None = None) -> list[tuple[str, dict | Exception]]:
    def group(sources):
        out = []
        for i, s in enumerate(sources):
            if i:
                time.sleep(0.5)   # NCBI allows 3 requests a second
            try:
                out.append((s["id"], fetch_one(s)))
            except Exception as e:  # noqa: BLE001 — one bad source must not hide the others
                out.append((s["id"], e))
        return out
    picked = [s for s in SOURCES.values() if not ids or s["id"] in ids]
    hosts = {}
    for s in picked:
        hosts.setdefault(s["url"].split("/")[2], []).append(s)
    with ThreadPoolExecutor(len(hosts) or 1) as ex:   # hosts in parallel, one request at a time to each
        return [r for g in ex.map(group, hosts.values()) for r in g]


def add_local(source_id: str, path: Path, permission: str, **meta) -> dict:
    """Index a document you obtained yourself (.txt or .md; '#' lines are section headings).
    `permission` says why AI use is allowed: who granted it and when. It is stored with the text."""
    if not permission.strip():
        raise ValueError("say who allowed AI use of this document, and when")
    raw = path.read_bytes()
    blocks, section = [], ["Full text"]
    for para in re.split(r"\n\s*\n|\n(?=#)", raw.decode("utf-8")):
        m = re.match(r"#+\s*(.+)", para.strip())
        if m:
            section, para = [clean(m[1])], para.strip()[m.end():]
        if para.strip():
            blocks.append({"section": section, "kind": "p", "text": clean(para)})
    known = next((s for s in REGISTRY["not_indexed"] if s["id"] == source_id), {})
    return _save({"id": source_id, "short": known.get("title", source_id), **known, **meta}, raw, blocks, permission=permission)


# ---------- chunk ----------
def _sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])\s+(?=[A-Z(≥≤<>])", text)


def _pieces(text: str) -> list[str]:
    """Split a long passage at sentence ends, repeating one sentence so a recommendation keeps its lead-in."""
    if len(text.split()) <= MAX_WORDS:
        return [text]
    out, cur = [], []
    for s in _sentences(text):
        if cur and len(" ".join(cur + [s]).split()) > MAX_WORDS:
            out.append(" ".join(cur)); cur = cur[-1:]
        cur.append(s)
    return out + [" ".join(cur)]


def chunk(doc: dict) -> list[dict]:
    merged = []
    for b in doc["blocks"]:
        last = merged[-1] if merged else None
        limit, sep = (MAX_WORDS, " ") if b["kind"] == "p" else (MAX_ROW_WORDS, "\n")
        if (last and b["kind"] == last["kind"] != "condition" and b["section"] == last["section"]
                and len((last["text"] + sep + b["text"]).split()) <= limit):
            last["text"] += sep + b["text"]
        else:
            merged.append(dict(b))
    out, seen = [], set()
    for b in merged:
        for text in _pieces(b["text"]):
            if len(text.split()) < 4 or (doc["id"], text) in seen:
                continue
            seen.add((doc["id"], text))
            section = " > ".join(s for s in b["section"] if s) or doc["title"]
            # the id comes from the content, so it survives re-fetching and changes when the wording does
            h = hashlib.sha256(f"{section}\n{text}".encode()).hexdigest()[:8]
            out.append({"id": f"{doc['id']}:{h}", "source_id": doc["id"], "source": doc["short"], "version": doc["version"],
                        "url": doc["url"], "section": section, "kind": b["kind"], "text": text})
    return out


def load_chunks() -> list[dict]:
    docs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(DATA.glob("*.json"))]
    if not docs:
        raise FileNotFoundError("No guidelines yet. Run: python -m app.rag fetch")
    # The team's own table, on computers that have it. It is not in the repo, which is public.
    table = DATA.parent / "workbook.json"
    if table.exists():
        docs.append(json.loads(table.read_text(encoding="utf-8")))
    return [c for d in docs for c in chunk(d)]
