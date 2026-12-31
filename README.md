# Herbeat Backend

A clinician-facing agent backend for patient consultations. The portal
pre-materialises EHR data from four hospitals into a single `portal` schema,
with every clinical row carrying its `source_hospital`. On top of it, a
three-lane router sends each question down the shallowest path that will
answer it, while a tiered memory layer and a hybrid retrieval index keep
follow-ups cheap.

Herbeat also speaks **MCP (Model Context Protocol)** in both directions:
other systems can call Herbeat's tools (`run_sql`, `search_reports`, …) by
treating us as an MCP server, and the agentic lane can consume tools from
external MCP servers (drug databases, imaging AI, UpToDate, …) by treating
us as an MCP client. See [MCP](#mcp) below.

All patient data is synthetic. The reference population used for percentiles
is also synthetic.

---

## Architecture: router → 3 lanes

```
             ┌─────────── Router (rules + optional Haiku confirm) ───────────┐
             │                                                                │
             ▼                                                                ▼
     Fast lane                         Standard lane                   Agentic lane
     (no retrieval)                    (6-stage pipeline)              (ReAct tool-use loop)
  ─────────────────             ──────────────────────────         ──────────────────────────
  chitchat                       s1 patient info                    LangGraph (LLM + tools):
  ui_action (regex)              s2 schema retrieval + plan           search_schema
  echo (history)                 [2.5 facts-cache short-circuit]      run_sql
                                 s3 SQL generation                    search_reports
                                 s4 validation                      Verifier retry loop
                                 s5 execution + percentiles         Per-kind system prompt
                                 5.5 reports RAG                    (reasoning / report /
                                 s6 summary                          drug / risk / treatment)
                                 s7 verifier
```

| Lane | Kinds the router sends here | What it does | Cost |
|---|---|---|---|
| **fast**      | `chitchat`, `ui_action`, `echo`                                   | No LLM retrieval. Templated replies, regex-parsed UI commands, history echo. | ~0 |
| **standard**  | `data_lookup`, `knowledge`                                         | The 6-stage SQL pipeline with a facts-cache short-circuit. One deterministic pass. | 1–2 LLM calls |
| **agentic**   | `reasoning`, `report`, `drug`, `risk`, `treatment`                 | Multi-tool ReAct loop with a verifier retry. Kind-specific system prompt addendum. | N LLM rounds |

The router is rule-based (`app/pipeline/s0_router.py`). When the top rule's
confidence is below the threshold **and** an OpenRouter key is configured, a
cheap Haiku call confirms or overrides the rule.

### Standard lane — 6 stages + facts-cache short-circuit

| Stage | File | What it does |
|---|---|---|
| ① patient info          | `app/pipeline/s1_patient.py`  | Resolves `patient_id` from the portal (or a legacy `mrn` for dev). |
| ② filter schema         | `app/pipeline/s2_schema.py`, `app/vector_index.py` | Builds a vector over tables + measure codes at startup. BGE-small-en-v1.5 is the primary encoder (hashed BoW is the fallback if `sentence-transformers` is absent). The LLM picks tables + codes from the top hits. |
| **②·5 facts cache**     | `app/memory.py`               | If `(patient_id, intent)` is cached within TTL, skip SQL — jump straight to reports + summary. |
| ③ SQL generation        | `app/pipeline/s3_sqlgen.py`, `app/sql_templates.py` | Writes SQL against the single `portal` schema, filtered by `patient_id`. |
| ④ validation            | `app/pipeline/s4_validate.py` | sqlglot parse, single-statement + read-only + allowlisted schemas + `patient_id = <session>` guard, plus a PostgreSQL `EXPLAIN`. |
| ⑤ execution             | `app/pipeline/s5_execute.py`  | Read-only transaction with statement timeout. Computes percentiles, including derived values (BMI, non-HDL). |
| **⑤·5 reports RAG**     | `app/retrieval/hybrid.py`     | Query-specific hybrid search over `portal.report_chunks`. Patient-scoped. |
| ⑥ summary               | `app/pipeline/s6_summary.py`  | LLM writes the reply or diagnostic report from merged `Facts`. |
| ⑦ verifier              | `app/pipeline/s7_verify.py`   | Deterministic post-check: every numeric claim matches `Facts` within tolerance, every out-of-range value is mentioned, no contraindication rules fire. |

### Agentic lane — tool-use loop

Built on LangGraph. The model drives tool selection; we only dispatch:

```
START → agent ──(finish_reason=tool_calls)──► tools ──► agent
          │
          └──(stop)──► verifier ──(pass)──► END
                             │
                             └──(fail + retries>0)──► agent
```

Tools (`app/pipeline/tools.py`):

| Tool              | Does                                                              |
|-------------------|-------------------------------------------------------------------|
| `search_schema`   | Top-k tables + measure codes from the startup vector index.       |
| `run_sql`         | Validate + execute a SELECT. `patient_id` is injected from the session — the LLM can’t spoof it. |
| `search_reports`  | Hybrid BM25 + dense retrieval over the patient’s report chunks.   |

Any tools surfaced by external MCP servers (see [MCP](#mcp)) are appended to
this list at runtime with a `<server>__<tool>` namespace prefix, so the LLM
can call them exactly the same way as the built-in three.

Each of the 5 agentic kinds (`reasoning`, `report`, `drug`, `risk`,
`treatment`) gets its own addendum to the base system prompt — output format
for `report`, drug-interaction checklist for `drug`, risk-score input list
for `risk`, and so on. See `_KIND_ADDENDUM` in
`app/pipeline/agentic_loop.py`.

---

## Memory

Three tiers behind one `MemoryStore` interface (`app/memory.py`). Backends:
in-process dict (default) or Postgres (`agent_mem.*` schema — see
`db/sql/agent_memory.sql`).

| Tier         | Key                      | Purpose                                                        | Who writes      | Who reads                      |
|--------------|--------------------------|----------------------------------------------------------------|-----------------|--------------------------------|
| short-term   | `(thread_id, patient_id)`| Rolling conversation messages (capped per thread)              | every endpoint  | all three lanes                |
| scratchpad   | `(thread_id, patient_id)`| Per-run intermediate outputs (plan, queries, facts)            | standard lane   | — (reserved; cleared each run) |
| facts cache  | `(patient_id, intent)`   | TTL-bounded `Facts` reuse so repeat questions skip SQL         | standard lane   | standard lane (②·5)            |

Switching patient must open a new thread — the key pair `(thread_id, mrn/patient_id)` is explicit so an accidentally-reused thread still separates buckets.

---

## Retrieval

Patient-scoped hybrid search over `portal.report_chunks` (`app/retrieval/`):

- **BM25** via Postgres `tsvector` (generated column) + GIN index.
- **Dense** via `BAAI/bge-small-en-v1.5` (384 dims) stored in a pgvector column.
- **Fusion** via Reciprocal Rank Fusion (k=60).
- **Scope**: every query starts with `WHERE patient_id = $1`, a btree
  pre-filter. At ~100 patients × hundreds of chunks each, exact cosine
  after the btree filter beats HNSW post-filter (which traverses by
  similarity before applying the filter and can silently drop results).

If `sentence-transformers` fails to load, the dense signal is skipped and
the hybrid falls back to lexical-only — never crashes the tool loop.

Ingestion (one-shot):
```bash
python -m app.retrieval.ingest              # all reports
python -m app.retrieval.ingest --patient UW-A
python -m app.retrieval.ingest --rebuild    # TRUNCATE first
```

---

## LLM

The real LLM is routed through **OpenRouter** (OpenAI-compatible API), used
via the `openai` SDK. Four files make LLM calls:

| File                           | Where it hits the API                                       |
|--------------------------------|-------------------------------------------------------------|
| `app/llm.py`                   | `OpenRouterLLM._summarize` — standard lane summary          |
| `app/pipeline/s0_router.py`    | `_llm_confirm` — Haiku router confirmation (low confidence) |
| `app/pipeline/fast_lane.py`    | `handle_chitchat` — one-shot chat                           |
| `app/pipeline/agentic_loop.py` | `agent_node` — multi-round tool-use loop                    |

Without `ANTHROPIC_API_KEY` set, every path falls back to a deterministic
`MockLLM` with templated answers. The env var name is historical — the key
is an OpenRouter key and the model ids are OpenRouter slugs (e.g.
`anthropic/claude-sonnet-4.5`).

Config (`.env` or shell):
```
ANTHROPIC_API_KEY=sk-or-v1-...
ANTHROPIC_MODEL=anthropic/claude-sonnet-4.5
ANTHROPIC_ROUTER_MODEL=anthropic/claude-haiku-4.5
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1   # optional override
MEMORY_BACKEND=in_memory                            # or "postgres"
EXTERNAL_MCP_SERVERS=[]                             # see "MCP" below
```

---

## MCP

Herbeat is both an **MCP server** (exposes its tools) and an **MCP client**
(consumes tools from other servers). The in-process agentic loop still calls
internal tools directly for zero IPC overhead — MCP only kicks in at the two
external boundaries.

### Server — expose Herbeat's tools to other systems

`app/mcp/server.py` wraps the agentic tool surface
(`search_schema`, `run_sql`, `search_reports`) plus a high-level
`answer_data_lookup` convenience tool. Stdio transport.

```bash
python -m app.mcp.server
```

Because MCP tool calls are stateless, every schema exposed here promotes
`patient_id` to an **explicit required argument** — external callers can't
share our in-process session ctx. Authn/authz for which `patient_id` a
consumer may query is left to the layer fronting the transport.

Any MCP client (Claude Desktop, another agent framework, a sibling UW
service) can register this command and get our tools automatically.

### Client — consume tools from external MCP servers

`app/mcp/client.py` reads `EXTERNAL_MCP_SERVERS` at startup, opens one
persistent stdio session per server, fetches each server's `list_tools`,
and makes them available to the agentic loop. External tool names are
namespaced as `<server>__<tool>` so there's no collision risk with ours.

Configure via env var (JSON list):
```jsonc
EXTERNAL_MCP_SERVERS='[
  {"name":"drugs","transport":"stdio","command":"python","args":["-m","mycompany.drug_mcp"]},
  {"name":"guidelines","transport":"stdio","command":"node","args":["/path/uptodate-mcp.js"]}
]'
```

The agentic loop merges schemas automatically — the LLM will see
`drugs__check_interactions`, `guidelines__lookup`, etc. alongside the
built-in tools, and `tools_node` routes external calls through the MCP
client instead of `tools.handle()`.

If `EXTERNAL_MCP_SERVERS` is empty (the default), the client is idle and
the agentic loop sees only the three internal tools — nothing to configure.

---

## Guideline library

General medical knowledge, separate from the patient data: 9 published guidelines and statements (AHA, ACC/AHA, CDC, USPSTF,
FDA, MHRA) on postpartum cardiovascular risk, hypertension in pregnancy, contraception, depression screening and medicine
safety. It needs no database. **The API and the agent do not use it yet.**

```bash
python -m app.rag fetch                         # download the guidelines from their publishers into data/guidelines
python -m app.rag search "Is losartan safe while nursing?"      # the first search also fetches the models, ~150 MB
python -m app.rag report patient.json           # cited report from a free local model (Ollama, qwen3.5:4b)
pytest -q tests/test_rag.py
```

- `app/rag/sources.json`: every source with version, URL and terms of use, and the ones we may not index, with the reason.
  The repo is public and some texts need permission to redistribute, so **do not commit `data/`**.
- `corpus.py` cuts by section, table row or recommendation; `retrieve.py` is BM25 + vectors + reranker.
- `citations.py` withholds a finding whose quote is not in the cited passage, or whose numbers are in neither the passage nor the record.
- `patient.json` has the fields of `app/rag/patient.py`, e.g.
  `{"age": 36, "weeks_postpartum": 20, "pregnancies": [{"preeclampsia": true}], "sbp": 118, "dbp": 74}`.
- The 2019 ACC/AHA lipid thresholds are superseded by the 2026 dyslipidemia guideline, which we do not have.
- A guideline you hold with permission: `python -m app.rag add ID FILE --version ... --url ... --permission "who, when"`.

---

## Database

```
portal.patients        patients, mrn still kept as a legacy alias
portal.encounters      encounters + source_hospital
portal.observations    labs + vitals + source_hospital
portal.diagnoses       ICD-10 + source_hospital
portal.medications     active + stopped + source_hospital
portal.social_history
portal.reports         free-text clinical notes
portal.report_chunks   hybrid index: body + tsv + vector(384)  (retrieval.sql)
hub.hospitals          display-name lookup joined via source_hospital
hub.ref_population     synthetic percentile reference
hub.percentile()       percentile function
agent_mem.*            memory backend when MEMORY_BACKEND=postgres (optional)
```

The portal is pre-materialised from four source hospitals during ingestion
(`db/sql/central.sql`). The `source_hospital` column on every clinical table
is how we preserve provenance without physically splitting the data.

---

## Running

### Option 1: Docker (recommended)

```bash
docker compose up --build
# Open http://localhost:8000
```

First startup seeds the portal. `docker compose down -v` wipes it.

### Option 2: Local PostgreSQL 16

Requires PostgreSQL 16 + the `vector` extension (pgvector). Run the setup
as a superuser:

```bash
# 1. Install pgvector (mac)
brew install pgvector

# 2. Create databases + seed portal
PGHOST=/var/run/postgresql PGUSER=postgres bash db/setup.sh

# 3. Enable extensions (as superuser) and apply the retrieval migration
psql -U postgres -d agent_hub -c "CREATE EXTENSION IF NOT EXISTS vector;"
psql "$DATABASE_URL" -f db/sql/retrieval.sql

# 4. Python env
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 5. Ingest report chunks (needs portal.reports to be populated first)
python -m app.retrieval.ingest

# 6. Start the API
export DATABASE_URL="postgresql://agent_reader:agent_reader@localhost:5432/agent_hub"
uvicorn app.main:app --reload --port 8000

# 7. (Optional) Expose Herbeat's tools over MCP in a separate process
python -m app.mcp.server
```

### Loading the 100 made-up patients and the reports

`db/setup.sh` already loads the made-up patients (`db/sql/synthetic_*.sql`). The report PDFs are not in the repo:
put them in `data/report_sheets/<MRN>/` first. Then, as the database owner:

```bash
export LOAD_DATABASE_URL="postgresql://postgres:postgres@localhost:5432/agent_hub"
export MEMORY_DATABASE_URL="$LOAD_DATABASE_URL"        # agent_writer may not read portal.reports
python -m app.load_data data/report_sheets app/static/reports   # one unit per test, no copies; PDF text -> portal.reports
python -m app.retrieval.ingest                                  # portal.reports -> chunks + vectors
```

Hospitals that contradict each other and results without a usable unit are listed in `portal.needs_review`.
Retrieval on these patients: `python -m benchmarks.eval_retrieval --compare --golden benchmarks/retrieval_golden_patients.jsonl`
(written by `python -m benchmarks.make_patient_golden`).

On Windows without Docker, `start_local.ps1` starts the database in `data\pg` and the page on port 8011.

### Tests

```bash
pytest -q
```

### Evaluation

Retrieval quality, hybrid vs lexical baseline:
```bash
python -m benchmarks.eval_retrieval --compare --k 5
```
Reports `Recall@k` + `MRR` per method. Fill in `relevant_report_ids` in
`benchmarks/retrieval_golden.jsonl` before running — queries without a gold
list will show as misses.

SQL-injection / exfiltration adversarial suite:
```bash
python -m benchmarks.adversarial_sql
```

---

## API

| Method | Path                                      | Purpose                                                                            |
|--------|-------------------------------------------|------------------------------------------------------------------------------------|
| GET    | `/`                                       | EHR page with the agent widget, pre-populated with query data on load              |
| GET    | `/api/health`                             | Database + schema index + LLM status                                               |
| GET    | `/api/patients`                           | Portal patient directory                                                           |
| GET    | `/api/patients/{mrn}/context`             | Indicators / Sources / Findings for the sidebar tabs                               |
| GET    | `/api/patients/{mrn}/report`              | Pre-rendered diagnostic report                                                     |
| GET    | `/api/reports` · `/reports/{mrn}/{file}`  | Report library (list + fetch a single report)                                      |
| POST   | `/api/agent/chat`                         | Chat turn. Body: `{"messages":[{"role":"user","content":"..."}],"mrn":"..."}`      |

```bash
curl -s localhost:8000/api/agent/chat -H 'content-type: application/json' \
  -d '{"messages":[{"role":"user","content":"Why is she so tired?"}],"patient_id":"UW-A"}'
```

Response: `{reply, citations, intent, route, pipeline:[…]}` where `route` is
the Router's decision and `pipeline` is the trace the frontend renders under
"How I got this". Agentic-lane responses also include `verification` and the
tool-call trace.

### Question kinds (what the Router emits)

| Lane       | Kind          | Example                                                               |
|------------|---------------|-----------------------------------------------------------------------|
| fast       | `chitchat`    | "hi", "thanks", "再解释一下"                                           |
| fast       | `ui_action`   | "open indicators tab", "导出报告"                                      |
| fast       | `echo`        | "say that again"                                                      |
| standard   | `data_lookup` | "latest HbA1c", "her LDL trend"                                       |
| standard   | `knowledge`   | "what's the ADA cutoff for A1c"                                       |
| agentic    | `reasoning`   | "differential for her fatigue"                                        |
| agentic    | `risk`        | "10-year ASCVD risk"                                                  |
| agentic    | `treatment`   | "should we start a statin?"                                           |
| agentic    | `drug`        | "interaction between warfarin and the new antibiotic"                 |
| agentic    | `report`      | "draft the diagnostic report"                                         |

---

## Directory

```
app/
  main.py                FastAPI routes, serves the frontend page
  config.py              Env-var config, loads .env
  llm.py                 LLM interface (MockLLM + OpenRouterLLM)
  mock_responses.py      Deterministic answers used when no API key is set
  memory.py              3-tier memory (short-term / scratchpad / facts cache)
  facts.py               Query results → merged patient view + derived calcs
  clinical.py            BMI, BP staging, eGFR (CKD-EPI 2021), metabolic syndrome, AHA PREVENT
  vector_index.py        Startup schema vector (BGE primary, hashed BoW fallback)
  frontend_adapter.py    Shape adapter for window.Herbeat on the frontend
  catalog.py             Indicator codes, display names, synonyms
  sql_templates.py       SQL shapes emitted by the standard lane
  pipeline/
    __init__.py          6-stage pipeline + facts-cache short-circuit
    s0_router.py         Rule-based router + Haiku confirm
    s1_patient.py … s7_verify.py
    fast_lane.py         chitchat / ui_action / echo
    agentic_loop.py      LangGraph ReAct loop + per-kind prompts
    tools.py             Tool schemas (OpenAI function-calling) + dispatch
  retrieval/
    __init__.py          search()
    embedder.py          BGE-small-en-v1.5 singleton
    chunker.py           Sentence-aware ~500-char windows with overlap
    hybrid.py            BM25 + dense + RRF, patient-scoped
    ingest.py            CLI: chunk + embed portal.reports → portal.report_chunks
  mcp/
    __init__.py          Package doc: Herbeat ↔ MCP, both directions
    server.py            Herbeat as MCP server (stdio). `python -m app.mcp.server`
    client.py            Herbeat as MCP client; connects to EXTERNAL_MCP_SERVERS
  static/index.html      Frontend page
db/
  setup.sh               Creates portal + hub + optional agent_mem
  init/00_setup.sh       Called automatically on first Docker startup
  sql/
    central.sql          portal schema, hub tables, percentile function
    hospital_schema.sql  Source-hospital DDL reference
    seed_*.sql           Per-hospital seed data (merged into portal)
    retrieval.sql        portal.report_chunks + GIN + btree + pgvector
    agent_memory.sql     agent_mem schema (optional Postgres memory backend)
benchmarks/
  eval_retrieval.py      Recall@k + MRR, hybrid vs lexical baseline
  retrieval_golden.jsonl Golden query set (fill in relevant_report_ids)
  adversarial_sql.py     SQL-injection / exfiltration suite
tests/                   pytest
```
