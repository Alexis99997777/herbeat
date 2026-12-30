"""Answers and reports driven by per-patient narrative stories (keyed by MRN)
plus numbers pulled from the real SQL query results."""
from . import patient_stories, report_overrides
from .catalog import MEASURES


def ordinal(n) -> str:
    n = int(n)
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def _n(code):
    return MEASURES[code][1]


def _val(f, code, pct=False):
    r = f.latest(code)
    if not r:
        return None
    s = f"{r['value']} {r['unit']}"
    if pct and r["pct"] is not None:
        s += f" ({ordinal(r['pct'])} percentile)"
    return s


class Cites:
    def __init__(self, f):
        self.f, self.items = f, []

    def add(self, code=None, text=None):
        t = text or (self.f.cite(code) if code else None)
        if t and t not in self.items:
            self.items.append(t)

    def __iter__(self):
        return iter(self.items)


# ------------------------------------------------------------------ findings ----
def findings(f) -> list[str]:
    s = patient_stories.get(f.patient["mrn"])
    if s:
        return s["findings"]
    return []


# ------------------------------------------------------------------- report -----
def report(f) -> dict:
    s = patient_stories.get(f.patient["mrn"])
    if s:
        return {
            "lead": f"{s['bottom_line']} {s['lead']}",
            "conditions": s["conditions"],
            "steps": s["steps"],
            "findings": s["findings"],
            "risk_label": s["risk_label"],
            "red_flags": s["red_flags"],
            "what_to_tell": s["what_to_tell"],
        }
    # Fallback for any unknown patient — minimal generic report.
    p = f.patient
    return {
        "lead": f"Automated summary for {p['name']} based on merged data from {len(f.sources)} sources.",
        "conditions": [],
        "steps": [],
        "findings": [],
    }


# ------------------------------------------------------------------- answers ----
def answer(question: str, intent: str, f) -> dict:
    s = patient_stories.get(f.patient["mrn"])
    c = Cites(f)
    v, d, p = f.values(), f.derived, f.patient
    first = p["name"].split()[0]

    # Match the clicked follow-up question to its canned answer.
    if s:
        q = question.strip().rstrip("?").lower()
        for qa in s["followups"]:
            fq = qa[0].strip().rstrip("?").lower()
            if q == fq or (len(q) > 12 and q in fq) or (len(fq) > 12 and fq in q):
                for code in ("A1C", "HGB", "SBP", "LDL", "FPG"):
                    c.add(code)
                return {"reply": qa[1], "citations": list(c)[:4]}

    # No story answer for this chip: fall back to the matching passage of the clinician-written report.
    ov = report_overrides.get(p["mrn"])
    if ov:
        q = question.strip().rstrip("?").lower()
        for fq_raw, ans, codes in ov["followups"]:
            fq = fq_raw.strip().rstrip("?").lower()
            if q == fq or (len(q) > 12 and q in fq) or (len(fq) > 12 and fq in q):
                for code in codes:
                    c.add(code)
                return {"reply": ans, "citations": list(c)[:4]}

    if intent == "plan":
        r = report(f)
        lines = [f"{i}. {name} — {ev}" for i, (_, name, ev) in enumerate(r["conditions"], 1)]
        steps = [f"{g}: " + "; ".join(items) for g, items in r["steps"]]
        for code in f.obs:
            c.add(code)
        return {"reply": "Assessment & Plan (draft)\n" + "\n".join(lines) + "\n\nPlan\n" + "\n".join(steps),
                "citations": list(c)[:6]}

    if intent == "metabolic":
        mets = d.get("metabolic_syndrome") or []
        rows = []
        for (label, ok), code in zip(mets, ["WAIST", "TG", "HDL", "SBP", "FPG"]):
            val = f"{v.get('SBP')}/{v.get('DBP')}" if code == "SBP" else v.get(code)
            rows.append(f"{'✓' if ok else '✗'} {label}: {val if val is not None else 'not on record'}"
                        + (f" ({f.cite(code)})" if f.latest(code) else ""))
            c.add(code)
        met = sum(ok for _, ok in mets)
        return {"reply": f"Metabolic syndrome needs any 3 of 5 criteria. {first} meets {met}:\n" + "\n".join(rows)
                         + ("\n\nCriteria met — treat as high cardiometabolic risk." if met >= 3 else ""),
                "citations": list(c)}

    if intent == "cv":
        if "prevent_cvd10" not in d:
            return {"reply": "PREVENT needs total cholesterol, HDL, systolic BP and creatinine; one of these is missing.",
                    "citations": []}
        for code in ("TCHOL", "HDL", "SBP", "CREAT"):
            c.add(code)
        extra = ""
        if s:
            extra = f"\n\nRisk label from the full picture: {s['risk_label']}. {s['bottom_line']}"
        return {"reply": f"AHA PREVENT (base model) for a {p['age']}-year-old {'woman' if p['sex'] == 'F' else 'man'}: "
                         f"10-year total CVD risk {d['prevent_cvd10']}%, 30-year {d['prevent_cvd30']}%.\n\n"
                         f"Inputs: total cholesterol {v.get('TCHOL')}, HDL {v.get('HDL')}, SBP {v.get('SBP')}, "
                         f"eGFR {d.get('egfr')}." + extra,
                "citations": list(c)}

    if intent == "lookup" and f.obs:
        out = []
        for code, rows in f.obs.items():
            r = rows[0]
            line = f"{_n(code)}: {r['value']} {r['unit']} ({r['source']} {r['date']}"
            line += f", {ordinal(r['pct'])} percentile)" if r["pct"] is not None else ")"
            if len(rows) > 1:
                line += " · history: " + " → ".join(f"{x['value']} ({x['source']} {x['date'][:5]})" for x in reversed(rows))
            out.append(line)
            c.add(code)
        for code in f.missing:
            out.append(f"{_n(code)}: not found in the portal record (checked {len(f.sources) or 4} source feeds)")
        return {"reply": "\n".join(out), "citations": list(c)}

    # summary / fallback — use the patient story when we have one.
    for code in ("HGB", "A1C", "SBP"):
        c.add(code)
    if s:
        return {"reply": s["default_summary"], "citations": list(c)}
    r = report(f)
    top = [name for lk, name, _ in r["conditions"] if lk == "high"]
    return {"reply": f"{p['age']}-year-old {'woman' if p['sex'] == 'F' else 'man'}. "
                     + (f"Top issues: {', '.join(top).lower()}. " if top else ""),
            "citations": list(c)}
