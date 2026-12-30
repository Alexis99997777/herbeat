"""Shapes pipeline output into the exact objects the frontend widget reads
(window.Herbeat: patient, sources, raw, flags, report, derivedPct)."""
from pathlib import Path

from . import patient_stories, report_overrides
from .catalog import DISPLAY_ORDER, MEASURES
from .facts import num

SOURCE_COLORS = {"uw": "#4b2e83", "swedish": "#2f6fae", "evergreen": "#2e8b57", "vmason": "#d94a7b"}


def _ref(r):
    lo, hi = r["ref_low"], r["ref_high"]
    if lo is not None and hi is not None:
        return f"{lo}–{hi}"
    if hi is not None:
        return f"≤{hi}"
    if lo is not None:
        return f"≥{lo}"
    return None


def _flag(r):
    if r["ref_high"] is not None and r["value"] > r["ref_high"]:
        return "H"
    if r["ref_low"] is not None and r["value"] < r["ref_low"]:
        return "L"
    return None


def raw_groups(f) -> dict:
    groups = {"Vitals": [], "Labs": []}
    for code in DISPLAY_ORDER:
        r = f.latest(code)
        if not r:
            continue
        key, name, group, _ = MEASURES[code]
        item = {"k": key, "n": name, "v": r["value"], "u": r["unit"], "src": r["source"], "d": r["date"],
                "trend": [x["value"] for x in reversed(f.obs[code])]}
        if (ref := _ref(r)):
            item["ref"] = ref
        if (flag := _flag(r)):
            item["f"] = flag
        if r["pct"] is not None:
            item["pct"] = int(r["pct"])
        groups[group].append(item)

    p, risk, v = f.patient, f.risk, f.values()
    a1c = v.get("A1C")
    dm = a1c is not None and a1c >= 6.5
    groups["Cardiovascular risk inputs"] = [
        {"k": "age", "n": "Age", "v": p["age"], "u": "y", "src": "Patient record"},
        {"k": "female", "n": "Sex", "v": 1 if p["sex"] == "F" else 0, "t": "Female" if p["sex"] == "F" else "Male", "src": "Patient record"},
        {"k": "smk", "n": "Current smoking", "v": 1 if risk.get("smoking") == "current" else 0,
         "t": "Yes" if risk.get("smoking") == "current" else f"No ({risk.get('smoking', 'unknown')})", "src": risk.get("social_source") or "—"},
        {"k": "dm", "n": "Diabetes", "v": int(dm),
         "t": "Yes" if dm else ("No (prediabetes)" if a1c is not None and a1c >= 5.7 else "No"), "src": f.latest("A1C")["source"] if a1c is not None else "—"},
        {"k": "bptx", "n": "On BP medication", "v": int(risk.get("bp_tx", False)), "t": "Yes" if risk.get("bp_tx") else "No", "src": f"{len(f.sources) or 1} source{'s' if (len(f.sources) or 1) != 1 else ''} merged"},
        {"k": "statin", "n": "On statin", "v": int(risk.get("statin", False)), "t": "Yes" if risk.get("statin") else "No", "src": f"{len(f.sources) or 1} source{'s' if (len(f.sources) or 1) != 1 else ''} merged"},
    ]
    if risk.get("family_history"):
        groups["Cardiovascular risk inputs"].append(
            {"k": "fhx", "n": "Family history of early ASCVD", "v": 1, "t": risk["family_history"], "src": risk.get("social_source")})
    return groups


INDICATORS_DIR = Path(__file__).parent / "static" / "indicators"


def indicators_html(mrn: str):
    """Hand-designed Indicators panel for this patient (static/indicators/<MRN>.html), if one exists."""
    if not mrn or any(c in mrn for c in "/\\."):
        return None
    f = INDICATORS_DIR / f"{mrn}.html"
    return f.read_text(encoding="utf-8") if f.is_file() else None


def boot(out: dict) -> dict:
    """Payload the Herbeat plugin renders for the clinician.

    Herbeat's whole job is to show the clinician *analysis* of the structured
    data we extracted from the UW Medicine portal's PDFs/DOCs — Indicators,
    Sources, Findings, derived percentiles, risk scores. The native UW
    Medicine EHR doesn't surface these; that's why this plugin exists."""
    f, rep = out["facts"], out["report"]
    sbp = f.latest("SBP")
    story = patient_stories.get(f.patient["mrn"])
    followups = [q for q, _ in story["followups"]] if story else []
    ov = report_overrides.get(f.patient["mrn"])
    if ov:
        followups = [x[0] for x in ov["followups"]]
    return {
        "patient": {"name": f.patient["name"], "sex": f.patient["sex"], "age": f.patient["age"], "mrn": f.patient["mrn"]},
        "sources": [{"n": s["display_name"], "k": s["feed_type"], "c": SOURCE_COLORS.get(s["code"], "#888"), "r": s["records"]}
                    for s in out["source_counts"]],
        "raw": raw_groups(f),
        "indicatorsHtml": indicators_html(f.patient["mrn"]),
        "flags": rep["findings"],
        "report": {"lead": rep["lead"], "conditions": rep["conditions"], "steps": rep["steps"],
                   "risk_label": (ov["report"]["risk_label"] if ov else None) or rep.get("risk_label"),
                   "red_flags": rep.get("red_flags"), "what_to_tell": rep.get("what_to_tell"),
                   "designed": ov["report"] if ov else None},
        "followups": followups,
        "chief_complaint": story["chief_complaint"] if story else None,
        "derivedPct": {"bmi": f.derived.get("bmi_pct"), "nonhdl": f.derived.get("nonhdl_pct"),
                       "bp": int(sbp["pct"]) if sbp and sbp["pct"] is not None else None},
        "derived": {k: v for k, v in f.derived.items() if k != "metabolic_syndrome"},
        "config": {"endpoint": "/api/agent/chat", "botName": "Herbeat Agent"},
    }


def jsonable(x):
    """Trace/facts contain dates and Decimals; make them JSON-safe."""
    if isinstance(x, dict):
        return {k: jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if hasattr(x, "isoformat"):
        return x.isoformat()
    if type(x).__name__ == "Decimal":
        return num(x)
    return x
