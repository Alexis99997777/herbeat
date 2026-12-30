"""LLM client. Only a mock is provided: every task returns a rule-based answer
with simulated latency and token counts, and no network call is made.

To use a real model later, write a class with the same `call(task, prompt, **inputs)`
signature that sends `prompt` to the model and parses its JSON reply, then set
`llm = YourClient()` at the bottom of this file. Nothing else changes."""
import time
from dataclasses import dataclass, field

from . import config, mock_responses, sql_templates
from .catalog import MEASURES, DISPLAY_ORDER

# What each pipeline stage would ask the model.
PROMPTS = {
    "route": "Classify the clinician's question into an intent and write a retrieval query for the schema index.\nQuestion: {question}",
    "filter_schema": "From these candidate tables and measures, choose only what is needed to answer.\nQuestion: {question}\nIntent: {intent}\nCandidate tables:\n{tables}\nCandidate measures:\n{measures}\nReturn JSON {{tables, codes}}.",
    "write_sql": "Write PostgreSQL that reads the selected tables from the single `portal` schema and filters by patient_id. `source_hospital` is a column on every clinical table — JOIN hub.hospitals for the display name. Call hub.percentile() on the latest value of each code.\nPlan: {plan}\nPatient id: {patient_id}",
    "summarize": "Answer the clinician in 3-6 sentences using only these facts; cite the hospital and date for each value. Resolve any pronouns using the prior turns, but never invent numbers that are not in Facts.\nPrior turns:\n{history}\nQuestion: {question}\nFacts: {facts}",
    "report": "Write a diagnostic decision-support report: likely conditions ranked High / Moderate / Rule out with evidence, then next steps grouped Order / Treat / Follow up.\nFacts: {facts}",
}

INTENTS = {
    # intent: (trigger words, default codes, tables)
    "fatigue":   (["tired", "fatigue", "exhaust", "iron", "anemi", "anaemi"], ["HGB", "MCV", "FERRITIN", "IRON", "TIBC", "TSH", "HR"], ["observations"]),
    "outside":   (["outside", "external", "other hospital", "elsewhere", "changed", "new at"], [], ["encounters", "diagnoses"]),
    "metabolic": (["metabolic", "syndrome"], ["WAIST", "TG", "HDL", "SBP", "DBP", "FPG"], ["observations"]),
    "cv":        (["cardio", "heart disease", "prevent", "ascvd", "cvd", "risk score", "cardiac risk"], ["TCHOL", "HDL", "SBP", "DBP", "CREAT"], ["observations", "social_history", "medications"]),
    "plan":      (["plan", "assessment", "a&p", "a & p", "draft"], DISPLAY_ORDER + ["TSH"], ["observations", "encounters", "diagnoses", "social_history", "medications"]),
    "summary":   (["summar", "overview", "brief", "today"], DISPLAY_ORDER, ["observations", "encounters", "diagnoses", "social_history", "medications"]),
}
CONTEXT_INTENT = (DISPLAY_ORDER + ["TSH"], ["observations", "encounters", "diagnoses", "social_history", "medications"])


@dataclass
class LLMResult:
    task: str
    model: str
    prompt: str
    output: dict
    ms: int
    input_tokens: int
    output_tokens: int = field(default=0)


class MockLLM:
    model = "mock-claude"

    def call(self, task: str, prompt: str, **inputs) -> LLMResult:
        t0 = time.perf_counter()
        output = getattr(self, f"_{task}")(**inputs)
        if config.MOCK_LLM_LATENCY_MS:
            time.sleep(config.MOCK_LLM_LATENCY_MS / 1000)
        ms = int((time.perf_counter() - t0) * 1000)
        return LLMResult(task, self.model, prompt, output, ms,
                         input_tokens=len(prompt) // 4, output_tokens=len(str(output)) // 4)

    # ---- stage 2a: intent routing ------------------------------------------------
    def _route(self, question: str):
        q = question.lower()
        if q == "__context__":
            return {"intent": "context", "retrieval_query": "all vitals labs encounters diagnoses social history medications"}
        for intent, (words, codes, tables) in INTENTS.items():
            if any(w in q for w in words):
                extra = " ".join(MEASURES[c][3] for c in codes) + " " + " ".join(tables)
                return {"intent": intent, "retrieval_query": f"{question} {extra}"}
        return {"intent": "lookup", "retrieval_query": question}

    # ---- stage 2b: schema filtering ----------------------------------------------
    def _filter_schema(self, question: str, intent: str, table_hits: list, measure_hits: list):
        if intent == "context":
            codes, tables = CONTEXT_INTENT
        elif intent in INTENTS:
            codes, tables = INTENTS[intent][1], INTENTS[intent][2]
        else:  # lookup: trust the vector search
            best = measure_hits[0]["score"] if measure_hits else 0
            codes = [h["ref"]["code"] for h in measure_hits if h["score"] >= max(0.18, best * 0.7)][:4]
            tables = ["observations"] if codes else []
            if not codes:  # nothing specific: fall back to an overview
                return {"intent": "summary", "codes": DISPLAY_ORDER, "tables": INTENTS["summary"][2],
                        "reason": "No specific measure matched; answering with an overview."}
        used = sorted({h["ref"]["table"] for h in table_hits if h["ref"]["table"] in tables} | set(tables))
        return {"intent": intent, "codes": list(dict.fromkeys(codes)), "tables": used,
                "reason": f"Intent '{intent}' needs {', '.join(used) or 'no tables'}"
                          + (f" for {len(codes)} measures." if codes else ".")}

    # ---- stage 3: SQL generation -------------------------------------------------
    def _write_sql(self, plan: dict, patient_id: str, sex: str, age_band: str):
        queries = []
        if "observations" in plan["tables"] and plan["codes"]:
            queries.append({"name": "observations", "purpose": "Every reading of the selected measures, newest first, with population percentile for the latest",
                            "sql": sql_templates.observations(patient_id, plan["codes"], sex, age_band)})
        if "encounters" in plan["tables"]:
            queries.append({"name": "encounters", "purpose": "Visits and their diagnoses from the portal",
                            "sql": sql_templates.encounters(patient_id)})
        if "social_history" in plan["tables"] or "medications" in plan["tables"]:
            queries.append({"name": "risk_inputs", "purpose": "Smoking, family history and active medications",
                            "sql": sql_templates.risk_inputs(patient_id)})
        return {"queries": queries}

    def _write_derived_sql(self, values: dict, sex: str, age_band: str):
        return {"queries": [{"name": "derived_percentiles", "purpose": "Percentiles for values computed from the raw data (BMI, non-HDL)",
                             "sql": sql_templates.derived_percentiles(values, sex, age_band)}]}

    # ---- stage 6: answer + report ------------------------------------------------
    def _summarize(self, question: str, intent: str, facts, history=None):
        # Mock ignores history; a real LLM client will use it to resolve pronouns.
        return mock_responses.answer(question, intent, facts)

    def _report(self, facts):
        return mock_responses.report(facts)


class OpenRouterLLM(MockLLM):
    """Real LLM client via OpenRouter (OpenAI-compatible API). Subclasses
    MockLLM so stages that have not been migrated yet (route / filter_schema /
    write_sql / report) still resolve through the deterministic mock — only
    `_summarize` talks to the API for now.

    Fails safe: if the API call errors out, we fall back to the mock reply so
    the demo keeps working. Switch model / API key via env vars."""
    model = "openrouter"

    def __init__(self):
        from openai import OpenAI  # local import keeps `pip install` optional for mock-only deployments
        self._client = OpenAI(api_key=config.ANTHROPIC_API_KEY, base_url=config.OPENROUTER_BASE_URL)
        self.model = config.ANTHROPIC_MODEL

    def _summarize(self, question: str, intent: str, facts, history=None):
        import json as _json

        system = (
            "You are a clinical decision-support assistant speaking to a clinician. "
            "Answer in 3-6 sentences using ONLY the facts provided. Cite the hospital "
            "and date for each value you mention. Never invent numbers. If a value is "
            "missing from Facts, say so explicitly."
        )
        facts_digest = _json.dumps(
            {"patient": facts.patient,
             "latest": {c: facts.latest(c) for c in facts.obs},
             "derived": {k: v for k, v in facts.derived.items() if k != "metabolic_syndrome"},
             "missing": facts.missing,
             "outside_visits": len(facts.outside_encounters())},
            default=str,
        )[:3000]
        messages = [{"role": "system", "content": system}]
        for m in (history or []):
            if m.get("role") in ("user", "assistant") and m.get("content"):
                messages.append({"role": m["role"], "content": m["content"]})
        messages.append({"role": "user",
                         "content": f"Intent: {intent}\nQuestion: {question}\n\nFacts (authoritative, JSON):\n{facts_digest}"})

        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                max_tokens=config.ANTHROPIC_MAX_TOKENS,
                messages=messages,
            )
            text = (resp.choices[0].message.content or "").strip()
            return {"reply": text, "citations": []}
        except Exception as e:  # noqa: BLE001  — placeholder: don't break the demo if the API hiccups
            fallback = mock_responses.answer(question, intent, facts)
            fallback["reply"] = f"[openrouter fallback: {type(e).__name__}] " + fallback.get("reply", "")
            return fallback


# Back-compat alias — some imports still reference the old name.
AnthropicLLM = OpenRouterLLM


def _build_llm():
    if config.ANTHROPIC_API_KEY:
        try:
            return OpenRouterLLM()
        except Exception as e:  # noqa: BLE001  — openai package missing or init failed
            import logging
            logging.getLogger("herbeat").warning("OpenRouter init failed (%s); falling back to MockLLM", e)
    return MockLLM()


llm = _build_llm()
