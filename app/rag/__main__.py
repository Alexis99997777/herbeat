import argparse
import json
import sys
from pathlib import Path

from . import corpus


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m app.rag")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("fetch", help="download the guidelines listed in sources.json")
    s.add_argument("ids", nargs="*")
    s = sub.add_parser("add", help="index a document you obtained yourself (.txt or .md)")
    s.add_argument("id"); s.add_argument("file", type=Path)
    s.add_argument("--permission", required=True, help="who allowed AI use of this text, and when")
    s.add_argument("--version", required=True); s.add_argument("--url", required=True)
    s = sub.add_parser("search", help="search the guidelines")
    s.add_argument("query"); s.add_argument("-k", type=int, default=5)
    s.add_argument("--mode", choices=["bm25", "vector", "hybrid", "rerank"], default="rerank")
    s = sub.add_parser("report", help="write a cited report with a local model (free) or Claude (one paid API call)")
    s.add_argument("patient", type=Path, help="JSON file, fields as in app/rag/patient.py")
    s.add_argument("--with", dest="system", choices=["local", "claude"], default="local")
    s.add_argument("--show-prompt", action="store_true", help="print what would be sent, and send nothing")
    a = ap.parse_args()

    if a.cmd == "fetch":
        failed = 0
        for i, r in corpus.fetch_all(a.ids):
            bad = isinstance(r, Exception); failed += bad
            print(f"{'FAILED' if bad else 'ok':7}{i}: {r if bad else str(len(corpus.chunk(r))) + ' chunks'}")
        print("\nNot indexed, and why:")
        for s in corpus.REGISTRY["not_indexed"]:
            print(f"  {s['title']}: {s['why']}")
        sys.exit(bool(failed))
    if a.cmd == "add":
        d = corpus.add_local(a.id, a.file, a.permission, version=a.version, url=a.url)
        print(f"{len(corpus.chunk(d))} chunks from {a.file.name}")
        return
    from .retrieve import Retriever
    r = Retriever()
    if a.cmd == "search":
        for c in r.search(a.query, a.k, a.mode):
            print(f"{c['score']:8.3f}  {c['id']}  {c['source']} — {c['section']}\n          {c['text']}\n")
    else:
        from . import report
        from .patient import Patient
        p = Patient.model_validate_json(a.patient.read_text(encoding="utf-8"))
        if a.show_prompt:
            print(report.prompt(p, report.retrieve(p, r)))
        else:
            print(json.dumps(report.write(p, r, report.ask_claude if a.system == "claude" else report.ask_local), ensure_ascii=False, indent=2))


main()
