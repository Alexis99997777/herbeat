"""Merges the same patient's records from several hospitals: one unit per measure, one row per real
measurement, and every contradiction kept for a person to settle. Nothing here guesses which side is right.

Two readings are the same measurement when they were taken at the same minute (or on the same day, if one
hospital only passed on the date) and agree within what their printed digits can show. Same time, different
value, different hospitals: a conflict. Its value is None, so nothing is calculated from it."""
import re
from datetime import date, time
from decimal import Decimal
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("America/Los_Angeles")   # all four hospitals

_LB, _IN = 0.45359237, 2.54
_CHOL, _TG, _GLU = {"mmol/l": 38.67}, {"mmol/l": 88.57}, {"mmol/l": 18.016}
_UG = {"ug/dl": 1, "umol/l": 5.587}
# code: (unit used here, {other spelling, normalised: factor or function}, lowest and highest believable value, digits)
UNITS = {
    "HEIGHT": ("cm", {"in": _IN, "m": 100, "ft": 30.48}, 100, 230, 1), "WEIGHT": ("kg", {"lb": _LB, "lbs": _LB, "oz": _LB / 16, "g": .001}, 30, 350, 1),
    "WAIST": ("cm", {"in": _IN}, 40, 220, 1), "TEMP": ("°C", {"f": lambda x: (x - 32) / 1.8}, 30, 44, 1),
    "SBP": ("mmHg", {}, 50, 300, 0), "DBP": ("mmHg", {}, 20, 200, 0), "HR": ("bpm", {"/min": 1, "beats/min": 1}, 20, 250, 0),
    "RR": ("/min", {"breaths/min": 1, "bpm": 1}, 4, 70, 0), "SPO2": ("%", {}, 50, 100, 0),
    "TCHOL": ("mg/dL", _CHOL, 40, 1000, 0), "HDL": ("mg/dL", _CHOL, 5, 200, 0), "LDL": ("mg/dL", _CHOL, 5, 800, 0), "TG": ("mg/dL", _TG, 10, 10000, 0),
    "FPG": ("mg/dL", _GLU, 20, 1000, 0), "A1C": ("%", {"mmol/mol": lambda x: x * .09148 + 2.152}, 3, 20, 1),
    "CREAT": ("mg/dL", {"umol/l": 1 / 88.42}, .1, 25, 2), "HGB": ("g/dL", {"gm/dl": 1, "g/l": .1}, 2, 25, 1), "MCV": ("fL", {}, 40, 150, 0),
    "FERRITIN": ("ng/mL", {"ug/l": 1}, .5, 100000, 0), "IRON": ("µg/dL", _UG, 2, 1000, 0), "TIBC": ("µg/dL", _UG, 50, 1000, 0),
    "UACR": ("mg/g", {"mg/gcreat": 1, "ug/mg": 1, "ug/mgcreat": 1, "mg/mmol": 8.84}, 0, 30000, 0),
    "VITD": ("ng/mL", {"nmol/l": 1 / 2.496}, 1, 300, 1), "TSH": ("mIU/L", {"uiu/ml": 1}, 0, 500, 2),
    "TROP": ("ng/L", {"pg/ml": 1, "ng/ml": 1000}, 0, 1000000, 0),
}


def _unit(u: str) -> str:
    u = re.sub(r"\s", "", u or "").lower().replace("µ", "u").replace("μ", "u").replace("°", "").replace("inches", "in")
    return u.replace("mcg", "ug").replace("mciu", "uiu")


def convert(code: str, value, unit: str):
    """(value in our unit, None), or (None, why it can't be used)."""
    if code not in UNITS:
        return float(value), None
    want, others, low, high, _ = UNITS[code]
    u = _unit(unit)
    if u == _unit(want):
        x = float(value)
    elif u in others:
        f = others[u]
        x = f(float(value)) if callable(f) else float(value) * f
    else:
        return None, f"unit “{unit}” is not one we know for this test" if unit.strip() else "no unit was sent"
    if not low <= x <= high:
        return None, f"{value} {unit} is not believable, the unit may be wrong"
    return x, None


def _step(r) -> float:
    """Half of the last printed digit, in our unit."""
    v = r["value_num"]
    half = float(Decimal(5).scaleb(v.as_tuple().exponent - 1)) if isinstance(v, Decimal) else .5
    lo, hi = convert_free(r["code"], float(v) - half, r["unit"]), convert_free(r["code"], float(v) + half, r["unit"])
    return abs(hi - lo) / 2


def convert_free(code, x, unit):
    f = UNITS[code][1].get(_unit(unit), 1) if code in UNITS else 1
    return f(x) if callable(f) else x * f


def _same(a, b) -> bool:
    gap = abs(a["x"] - b["x"])
    same_unit = _unit(a["unit"]) == _unit(b["unit"])
    return gap <= (max(a["step"], b["step"]) if same_unit else a["step"] + b["step"]) + 1e-6


def _show(code, x, unit=None):
    """Rounded only if it was converted from another unit: a value sent in our unit stays as the lab printed it."""
    kept = unit is not None and (code not in UNITS or _unit(unit) == _unit(UNITS[code][0]))
    x = round(x, 6 if kept else UNITS[code][4] if code in UNITS else 2)
    return int(x) if float(x).is_integer() else x


def _printed(v) -> str:
    return str(v) if isinstance(v, (Decimal, str)) else f"{v:g}"


def observations(rows: list[dict]):
    """rows: hospital, source, code, value_num, unit, ref_low, ref_high, observed_at, own (measured there, not received).
    Returns (code -> readings newest first, conflicts, unreadable, copies removed)."""
    unreadable, by_code = [], {}
    for r in rows:
        x, why = convert(r["code"], r["value_num"], r["unit"])
        t = r["observed_at"].astimezone(LOCAL)
        if why:
            unreadable.append({"code": r["code"], "source": r["source"], "hospital": r["hospital"], "date": t.date(),
                               "value": f"{_printed(r['value_num'])} {r['unit']}".strip(), "why": why})
            continue
        r = {**r, "x": x, "t": t.replace(second=0, microsecond=0), "timed": t.time() != time(0)}
        r["step"] = _step(r)
        by_code.setdefault(r["code"], []).append(r)

    obs, conflicts, copies = {}, [], 0
    for code, rs in by_code.items():
        groups = []        # one per moment: a list of clusters, each a list of rows that agree
        for r in sorted(rs, key=lambda r: (not r["timed"], r["t"], not r.get("own", True))):
            near = [g for g in groups if (g[0][0]["t"] == r["t"] if r["timed"] and g[0][0]["timed"] else g[0][0]["t"].date() == r["t"].date())]
            hit = next((c for g in near for c in g if any(_same(r, o) for o in c)
                        and all(o["hospital"] != r["hospital"] or o["t"] == r["t"] for o in c)), None)
            if hit is not None:
                hit.append(r)
                copies += 1
                continue
            other = [g for g in near if all(o["hospital"] != r["hospital"] for c in g for o in c)]
            if other:
                min(other, key=lambda g: abs(g[0][0]["x"] - r["x"])).append([r])
            else:
                groups.append([[r]])
        readings = [_reading(code, g) for g in groups]
        readings.sort(key=lambda r: r["_t"], reverse=True)
        obs[code] = readings
        for i, r in enumerate(readings):
            if r.get("conflict"):
                conflicts.append({"kind": "result", "code": code, "date": r["_t"].date(), "newest": i == 0, "values": r["conflict"]})
    return obs, conflicts, unreadable, copies


def _reading(code, clusters):
    best = [min(c, key=lambda r: (not r.get("own", True), not r["timed"], r["step"])) for c in clusters]
    m = best[0]
    unit = UNITS[code][0] if code in UNITS else m["unit"]
    changed = _unit(m["unit"]) != _unit(unit)
    ref = lambda v: None if v is None else _show(code, convert_free(code, float(v), m["unit"]), m["unit"])
    out = {"obs_ids": [r.get("obs_id") for r in best], "value": _show(code, m["x"], m["unit"]), "unit": unit, "hospital": m["hospital"], "source": m["source"], "_t": m["t"],
           "date": m["t"].strftime("%m/%d/%Y"), "ref_low": ref(m["ref_low"]), "ref_high": ref(m["ref_high"]), "pct": None,
           "original": f"{_printed(m['value_num'])} {m['unit']}" if changed else None,
           "also_in": sorted({r["source"] for c in clusters for r in c} - {m["source"]}) if len(clusters) == 1 else []}
    if len(clusters) > 1:
        out["value"] = out["original"] = None
        out["conflict"] = [{"value": _show(code, r["x"], r["unit"]), "unit": unit, "source": r["source"]} for r in best]
        out["source"] = " / ".join(r["source"] for r in best)
    return out


# ---------------------------------------------------------------- medicines ----
BRANDS = {"procardia": "nifedipine", "adalat": "nifedipine", "trandate": "labetalol", "zestril": "lisinopril", "prinivil": "lisinopril",
          "vasotec": "enalapril", "norvasc": "amlodipine", "glucophage": "metformin", "lipitor": "atorvastatin", "crestor": "rosuvastatin",
          "zoloft": "sertraline", "feosol": "ferrous sulfate", "synthroid": "levothyroxine"}


def ingredient(name: str) -> str:
    words = re.split(r"\s+\d", name.lower())[0].split()
    base = " ".join(w for w in words if w not in ("er", "xl", "xr", "cc", "la", "sodium", "maleate", "hcl", "hydrochloride", "besylate", "tablet", "oral"))
    return BRANDS.get(base.split()[0], base) if base else name.lower()


def dose(name: str):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(mg|mcg|g|units)", name.lower())
    return (float(m[1]) * {"g": 1000, "mcg": .001}.get(m[2], 1), "units" if m[2] == "units" else "mg") if m else None


def medications(rows: list[dict]):
    """rows: hospital, source, name, cls, status, start. Returns (medicines being taken, conflicts).
    `sure` is False when another hospital says the same course was stopped."""
    per = {}
    for r in rows:      # each hospital's present view of a medicine is its newest entry
        k = (ingredient(r["name"]), r["hospital"])
        key = lambda x: (x["start"] or date.min, x["status"] == "active")
        if k not in per or key(r) > key(per[k]):
            per[k] = r
    meds, conflicts = [], []
    for ing in sorted({k[0] for k in per}):
        views = sorted((v for k, v in per.items() if k[0] == ing), key=lambda v: v["start"] or date.min, reverse=True)
        active = [v for v in views if v["status"] == "active"]
        if not active:
            continue
        newest = active[0]
        stopped = [v for v in views if v["status"] != "active" and (v["start"] or date.min) >= (newest["start"] or date.min)]
        doses = [v for v in active if v["start"] == newest["start"]]
        if stopped:
            conflicts.append({"kind": "medicine", "code": ing, "date": newest["start"], "newest": True,
                              "values": [{"value": f"{v['name']}: {v['status']}", "source": v["source"]} for v in [newest, *stopped]]})
        elif len({dose(v["name"]) for v in doses if dose(v["name"])}) > 1:
            conflicts.append({"kind": "dose", "code": ing, "date": newest["start"], "newest": True,
                              "values": [{"value": v["name"], "source": v["source"]} for v in doses]})
        meds.append({"name": newest["name"], "class": next((v["cls"] for v in views if v["cls"]), None), "source": newest["source"],
                     "also_in": sorted({v["source"] for v in active} - {newest["source"]}), "sure": not stopped})
    return meds, conflicts


def on_class(meds, cls):
    """True / False, or None when the only evidence is disputed."""
    hits = [m["sure"] for m in meds if (m["class"] or "") == cls]
    return True if any(hits) else (None if hits else False)


# ------------------------------------------------------------------ smoking ----
def smoking(rows: list[dict]):
    """rows: source, status, on. Going from never to current, or current to former, is a change over time.
    A "never" written on or after a day someone else recorded smoking is a contradiction."""
    rows = sorted(rows, key=lambda r: r["on"], reverse=True)
    if not rows:
        return "unknown", []
    clash = [(a, b) for a in rows for b in rows if a["status"] == "never" and b["status"] in ("former", "current") and a["on"] >= b["on"]]
    clash += [(a, b) for i, a in enumerate(rows) for b in rows[i + 1:] if a["on"] == b["on"] and a["status"] != b["status"] and "never" not in (a["status"], b["status"])]
    if not clash:
        return rows[0]["status"], []
    seen = []
    for pair in clash:
        for r in pair:
            v = {"value": f"{r['status']} ({r['on']:%m/%d/%Y})", "source": r["source"]}
            if v not in seen:
                seen.append(v)
    return None, [{"kind": "smoking", "code": "smoking", "date": rows[0]["on"], "newest": True, "values": seen}]


# ------------------------------------------------------- visits and problems ----
def _who(provider):
    return max(re.findall(r"[a-z]+", (provider or "").lower()), key=len, default="")


def encounters(items: list[dict]):
    """Joins the copies of one visit (same day, type and clinician). Returns (visits newest first, copies removed)."""
    out, copies = {}, 0
    for e in sorted(items, key=lambda e: (e["department"] or "").startswith("Outside")):
        k = (e["_d"], e["type"].lower(), _who(e["provider"]))
        first = out.get(k)
        if first is None or first["hospital"] == e["hospital"]:
            out[k if first is None else (*k, e["encounter_id"])] = {**e, "dx": [dict(d) for d in e["dx"]], "also_in": []}
            continue
        copies += 1
        first["also_in"].append(e["source"])
        known = {d["icd10"] for d in first["dx"]}
        first["dx"] += [dict(d) for d in e["dx"] if d["icd10"] not in known]
    return sorted(out.values(), key=lambda e: e["_d"], reverse=True), copies


def problems(items: list[dict]):
    """One line per ICD-10 code, newest status first; same day but different status is a conflict."""
    seen = {}
    for e in items:
        for d in e["dx"]:
            seen.setdefault(d["icd10"], []).append({**d, "source": e["source"], "hospital": e["hospital"], "on": d.get("noted_on") or e["_d"]})
    out, conflicts = [], []
    for code, ds in seen.items():
        ds.sort(key=lambda d: d["on"], reverse=True)
        top = [d for d in ds if d["on"] == ds[0]["on"]]
        clash = len({d["status"] for d in top}) > 1
        if clash:
            conflicts.append({"kind": "problem", "code": code, "date": ds[0]["on"], "newest": True,
                              "values": [{"value": f"{d['description']}: {d['status']}", "source": d["source"]} for d in top]})
        out.append({"icd10": code, "description": ds[0]["description"], "status": None if clash else ds[0]["status"], "date": ds[0]["on"].strftime("%m/%d/%Y"),
                    "_d": ds[0]["on"], "sources": sorted({d["source"] for d in ds}), "hospitals": {d["hospital"] for d in ds}})
    return sorted(out, key=lambda p: p["_d"], reverse=True), conflicts


def last_delivery(visits):
    return max((e["_d"] for e in visits if e["type"].lower() == "delivery"), default=None)
