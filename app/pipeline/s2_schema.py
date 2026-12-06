"""Stage 2 — filter schema model + schema vector database.

At startup the hub's information_schema is read for every hospital schema and
each table (with its columns) is embedded, together with every measure code.
For a question, the model routes the intent, the index returns the closest
tables and measures, and the model keeps only what the answer needs."""
from .. import db
from ..catalog import MEASURES, TABLE_DOCS
from ..llm import PROMPTS, llm
from ..vector_index import SchemaIndex

_index: SchemaIndex | None = None


def index() -> SchemaIndex:
    global _index
    if _index is None:
        idx = SchemaIndex()
        rows = db.query("""
            SELECT c.table_schema, c.table_name, string_agg(c.column_name, ' ' ORDER BY c.ordinal_position) AS cols,
                   h.display_name
            FROM information_schema.columns c
            JOIN hub.hospitals h ON h.code = c.table_schema
            GROUP BY 1, 2, 4""")
        for r in rows:
            idx.add("table", {"hospital": r["table_schema"], "table": r["table_name"]},
                    f"{r['display_name']} {r['table_name']} {TABLE_DOCS.get(r['table_name'], '')} columns {r['cols']}")
        for code, (_, name, group, words) in MEASURES.items():
            idx.add("measure", {"code": code}, f"{code} {name} {words} {group or ''}")
        _index = idx
    return _index


def run(question: str) -> dict:
    route = llm.call("route", PROMPTS["route"].format(question=question), question=question)
    rq = route.output["retrieval_query"]
    idx = index()
    table_hits = idx.search(rq, kind="table", k=10)
    measure_hits = idx.search(rq, kind="measure", k=8)
    prompt = PROMPTS["filter_schema"].format(
        question=question, intent=route.output["intent"],
        tables="\n".join(f"- {h['ref']['hospital']}.{h['ref']['table']} ({h['score']})" for h in table_hits),
        measures="\n".join(f"- {h['ref']['code']} ({h['score']})" for h in measure_hits))
    filt = llm.call("filter_schema", prompt, question=question, intent=route.output["intent"],
                    table_hits=table_hits, measure_hits=measure_hits)
    return {"route": route, "filter": filt, "plan": filt.output,
            "table_hits": table_hits, "measure_hits": measure_hits, "index_size": len(idx)}
