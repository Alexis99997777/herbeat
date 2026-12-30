"""Stage 0 — Router.

Classifies the clinician's question into one of three lanes, so we don't run
the full SQL/verification pipeline for a greeting and don't send a single
lookup through a multi-step agentic loop:

  fast      no retrieval, no LLM-driven tools. Chitchat / UI action / echo.
  standard  one tool in one direction (current SQL pipeline sits here).
  agentic   multi-tool loop with verifier retries (placeholder — v1 falls
            through to standard until the loop is wired).

v1 classifier is rule-based: keyword and regex matching over the question
plus a tiny look at the last turn (for pronoun-heavy follow-ups like
"what about her LDL?"). Rules are cheap, deterministic, and auditable —
three things we need in a clinical setting. When the Anthropic key is
configured a Haiku call confirms the rule for low-confidence cases
(see `_llm_confirm`).

The Route object is attached to the pipeline trace so the frontend can
show which lane a question took."""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

from .. import config

log = logging.getLogger("herbeat.router")


# Each kind maps to a lane. Order inside a lane roughly matches "catch early,
# cheap first". Keep this list short — every extra kind is another branch to
# reason about.
LANES: dict[str, str] = {
    # fast lane
    "chitchat":   "fast",
    "ui_action":  "fast",
    "echo":       "fast",
    # standard lane
    "data_lookup": "standard",
    "knowledge":   "standard",
    # agentic lane
    "reasoning":   "agentic",
    "report":      "agentic",
    "drug":        "agentic",
    "risk":        "agentic",
    "treatment":   "agentic",
}


@dataclass
class Route:
    lane: str          # "fast" | "standard" | "agentic"
    kind: str          # specific sub-type from LANES
    confidence: float  # 0.0–1.0, used to decide if we need an LLM confirm
    reason: str        # human-readable why, for the trace
    hits: list[str] = field(default_factory=list)  # which rules fired

    def as_trace(self) -> dict:
        return {"lane": self.lane, "kind": self.kind, "confidence": self.confidence,
                "reason": self.reason, "hits": self.hits}


# --- rule tables -------------------------------------------------------------
# Patterns are matched case-insensitively against the user's question. When
# multiple fire, the one listed first wins — so put the specific before the
# general.

_UI_ACTIONS = [
    # (regex, canonical action, extracted arg key, arg default)
    (r"\b(open|show|switch\s+to|go\s+to)\s+(the\s+)?(indicators?|diagnostic\s+report|sources?|reporting|report\s+library)\b", "open_tab", "tab", None),
    (r"\b(export|download|save)\s+(the\s+)?(report|pdf|chart)\b", "export", "target", "report"),
    (r"\b(close|dismiss)\s+(the\s+)?(panel|widget|chat)\b", "close_panel", None, None),
]

_CHITCHAT = re.compile(
    r"^\s*("
    r"hi|hello|hey|thanks?|thank\s+you|thx|bye|good\s+(morning|afternoon|evening)|"
    r"ok|okay|got\s+it|understood|sounds?\s+good|great|perfect|cool"
    r")\s*[!.?]*\s*$",
    re.IGNORECASE,
)

_ECHO = re.compile(
    r"\b(say\s+that\s+again|repeat\s+(that|what\s+you\s+said)|what\s+did\s+you\s+(just\s+)?say)\b",
    re.IGNORECASE,
)

# "Clarify" questions that only reference the prior turn are also fast-lane:
# "what do you mean", "explain that" — we answer from history+LLM, no new data.
_CLARIFY = re.compile(
    r"\b(what\s+do\s+you\s+mean|can\s+you\s+clarify|explain\s+that)\b",
    re.IGNORECASE,
)

# Data lookup: single-measure / single-fact asks that current SQL pipeline nails.
_DATA_LOOKUP = re.compile(
    r"\b("
    r"hba1c|ldl|hdl|tchol|triglyceride|tg|bp|blood\s+pressure|sbp|dbp|"
    r"hgb|hemoglobin|ferritin|tsh|creatinine|egfr|bmi|weight|waist|"
    r"what\s+is\s+(her|his)\s+(latest|last|recent|current)|"
    r"show\s+me\s+(her|his)"
    r")\b",
    re.IGNORECASE,
)

# Reasoning / risk / treatment / drug / report — these need multi-tool agentic flow.
_REASONING = re.compile(
    r"\b("
    r"metabolic\s+syndrome|"
    r"differential|rule\s+out|likely\s+(diagnosis|condition)|"
    r"assess(ment)?|diagnosis|diagnose|what\s+condition"
    r")\b",
    re.IGNORECASE,
)

_RISK = re.compile(
    r"\b("
    r"ascvd|cardiovascular\s+risk|10[-\s]?year\s+risk|prevent\s+score|"
    r"risk\s+score"
    r")\b",
    re.IGNORECASE,
)

_TREATMENT = re.compile(
    r"\b("
    r"should\s+(i|we|she|he)\s+(start|stop|change|prescribe|take)|"
    r"can\s+(i|we|she|he)\s+(start|prescribe|take)|"
    r"(start|prescribe|stop)\s+(statin|metformin|ace|arb|sglt|insulin)|"
    r"treatment\s+plan"
    r")\b",
    re.IGNORECASE,
)

_DRUG = re.compile(
    r"\b("
    r"(drug|medication)\s+(interaction|conflict)|contraindicat|"
    r"side\s+effects?|adverse\s+(effect|reaction)"
    r")\b",
    re.IGNORECASE,
)

_REPORT = re.compile(
    r"\b("
    r"write\s+(a|an|the)\s+(diagnostic\s+)?report|generate\s+(a|an|the)\s+report|"
    r"draft\s+(the|a|an)\s+(assessment|plan|a&p|a\s*&\s*p)"
    r")\b",
    re.IGNORECASE,
)

_KNOWLEDGE = re.compile(
    r"\b("
    r"guideline|standard\s+of\s+care|protocol|criteria\s+for|definition\s+of|"
    r"(ada|aha|uspstf|acc)\s+(guideline|recommendation|standard|criteria)|"
    r"what\s+(is|are)\s+(the\s+)?(ada|aha|uspstf|acc)"
    r")\b",
    re.IGNORECASE,
)


# --- classification ----------------------------------------------------------

def _match_ui(q: str) -> tuple[dict, list[str]] | None:
    for pat, action, arg_key, arg_default in _UI_ACTIONS:
        m = re.search(pat, q, re.IGNORECASE)
        if m:
            args = {}
            if arg_key:
                args[arg_key] = (m.group(m.lastindex) if m.lastindex else arg_default) or arg_default
            return {"action": action, "args": args}, [pat]
    return None


def classify(question: str, history: list | None = None) -> Route:
    """Rule-based lane classification. Returns a Route; caller can optionally
    override with LLM confirmation for low-confidence results.

    `history` is accepted so follow-up detectors (echo / clarify) can look at
    the prior assistant turn; v1 only uses it as a presence check."""
    q = (question or "").strip()
    if not q:
        return Route(lane="fast", kind="chitchat", confidence=1.0,
                     reason="empty input", hits=["empty"])

    # 1) UI commands — very specific regex, high confidence.
    ui = _match_ui(q)
    if ui is not None:
        return Route(lane="fast", kind="ui_action", confidence=0.95,
                     reason=f"UI command detected: {ui[0]['action']}", hits=ui[1])

    # 2) Echo of prior turn — needs history to make sense.
    if _ECHO.search(q):
        has_prior = bool(history and any(m.get("role") == "assistant" for m in history))
        return Route(lane="fast", kind="echo" if has_prior else "chitchat",
                     confidence=0.9 if has_prior else 0.6,
                     reason="repeat-request phrase", hits=["echo"])

    # 3) Clarify (also needs history to anchor the "that")
    if _CLARIFY.search(q) and history:
        return Route(lane="fast", kind="chitchat", confidence=0.75,
                     reason="clarification request referring to prior turn", hits=["clarify"])

    # 4) Short chitchat / greetings (standalone, no medical content)
    if _CHITCHAT.match(q):
        return Route(lane="fast", kind="chitchat", confidence=0.95,
                     reason="greeting / acknowledgement", hits=["chitchat"])

    # 5) Agentic triggers — check specific-before-general.
    for kind, pat in (("report", _REPORT), ("treatment", _TREATMENT),
                      ("risk", _RISK), ("drug", _DRUG), ("reasoning", _REASONING)):
        if pat.search(q):
            return Route(lane="agentic", kind=kind, confidence=0.8,
                         reason=f"{kind} keywords present — multi-tool reasoning needed",
                         hits=[kind])

    # 6) Knowledge (docs / guideline) — standard lane for v1 (docs RAG not wired yet)
    if _KNOWLEDGE.search(q):
        return Route(lane="standard", kind="knowledge", confidence=0.65,
                     reason="knowledge question — docs lane not wired yet, falls through to SQL pipeline",
                     hits=["knowledge"])

    # 7) Data lookup
    if _DATA_LOOKUP.search(q):
        return Route(lane="standard", kind="data_lookup", confidence=0.8,
                     reason="specific measure or data phrase detected", hits=["data_lookup"])

    # 8) Fallback — treat as standard lookup. This is the "won't hurt" option
    # since the SQL pipeline already handles general questions through s2 vector search.
    return Route(lane="standard", kind="data_lookup", confidence=0.4,
                 reason="no specific rule matched; defaulting to standard SQL lookup",
                 hits=["fallback"])


def route(question: str, history: list | None = None) -> Route:
    """Primary entrypoint. Rules first; if confidence is low and an Anthropic
    key is configured, Haiku gets to confirm or override."""
    r = classify(question, history=history)
    if r.confidence >= config.ROUTER_CONFIDENCE_THRESHOLD or not config.ANTHROPIC_API_KEY:
        return r
    confirmed = _llm_confirm(question, r)
    return confirmed or r


def _llm_confirm(question: str, rule_hint: Route) -> Route | None:
    """Ask the router model to classify when rules weren't confident. Falls
    back silently on any error — the rule-based Route is still a valid answer."""
    try:
        from openai import OpenAI
    except ImportError:
        return None
    try:
        client = OpenAI(api_key=config.ANTHROPIC_API_KEY, base_url=config.OPENROUTER_BASE_URL)
        system = (
            "You classify clinical chat questions into one of these kinds (return ONLY JSON):\n"
            "  fast lane:     chitchat, ui_action, echo\n"
            "  standard lane: data_lookup, knowledge\n"
            "  agentic lane:  reasoning, risk, treatment, drug, report\n"
            "Return JSON: {\"kind\": \"<kind>\", \"reason\": \"<one short clause>\"}. "
            "The 'kind' must be one of the listed names."
        )
        resp = client.chat.completions.create(
            model=config.ANTHROPIC_ROUTER_MODEL,
            max_tokens=120,
            messages=[
                {"role": "system", "content": system},
                {"role": "user",
                 "content": f"Question: {question}\n(Rule hint: kind={rule_hint.kind}, "
                            f"confidence={rule_hint.confidence:.2f})"},
            ],
        )
        text = resp.choices[0].message.content or ""
        # The model may wrap the JSON in prose; grab the first {...} blob.
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            return None
        parsed = json.loads(m.group(0))
        kind = parsed.get("kind")
        if kind not in LANES:
            return None
        return Route(lane=LANES[kind], kind=kind, confidence=0.85,
                     reason=f"haiku confirm: {parsed.get('reason', '')}",
                     hits=rule_hint.hits + ["haiku"])
    except Exception as e:  # noqa: BLE001
        log.debug("router haiku confirm failed: %s", e)
        return None
