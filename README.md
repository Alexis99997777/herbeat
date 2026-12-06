# Herbeat Backend

A physician-facing agent backend for patient consultations. It locates the same patient across 4 hospital databases, merges the data, computes clinical indicators and population percentiles, and generates answers and diagnostic reports.

All patient data is synthetic. The reference population used for percentiles is also synthetic.

---

## Architecture: one stage per file

```
① patient info ──► ② filter schema ──► ③ sql generate ──► ④ validation ──► ⑤ PostgreSQL ──► ⑥ answer summary ──► ⑦ verify
   s1_patient.py     s2_schema.py       s3_sqlgen.py        s4_validate.py    s5_execute.py     s6_summary.py         s7_verify.py
                     + vector_index.py  (Claude)            (sqlglot +        (postgres_fdw     (Claude)              (facts + coverage
                     (schema vectors)                        EXPLAIN)          + percentiles)                          + safety rules)
```

| Stage | What it does | File |
|---|---|---|
| ① patient information | Looks up the patient by home-hospital MRN, then matches the same person across all 4 hospitals using an exact match on first name + last name + date of birth + sex. Records with the same name but different DOB, or same DOB but different name, are excluded. | `app/pipeline/s1_patient.py` |
| ② filter schema + vector index | On startup, reads `information_schema` from the central hub and builds vectors for every table (with columns) and every indicator code across all 4 hospitals. The LLM determines the question intent, then selects the required tables and indicator codes from the retrieval results. | `app/pipeline/s2_schema.py`, `app/vector_index.py` |
| ③ sql generate model | Claude writes cross-hospital SQL: `UNION ALL` across each hospital's copy of the same table, filtered by each hospital's patient_id, calling `hub.percentile()` on the latest value. | `app/pipeline/s3_sqlgen.py`, `app/sql_templates.py` |
| ④ validation | Parses with sqlglot, then checks each rule: single statement, read-only, only accesses whitelisted schemas, no blacklisted functions, every hospital table is filtered by patient_id. If all checks pass, runs a PostgreSQL `EXPLAIN`. | `app/pipeline/s4_validate.py` |
| ⑤ send to PostgreSQL | Executes in a read-only transaction with a statement timeout. The central hub accesses the 4 hospital databases via `postgres_fdw`. Derived values such as BMI and non-HDL trigger an additional SQL query to compute their percentile. | `app/pipeline/s5_execute.py` |
| ⑥ generate answer summary | Claude writes the answer or diagnostic report from the merged Facts (not raw data rows). Every value is annotated with its source hospital and date. | `app/pipeline/s6_summary.py`, `app/mock_responses.py` |
| ⑦ verify | Deterministic post-check on the generated text, no LLM. Three layers: (1) every `<number> <unit>` in the summary must match a value in Facts within tolerance; (2) every abnormal lab (above `ref_high` / below `ref_low`) must be mentioned; (3) a small contraindication table flags unsafe combinations (ACE inhibitor + pregnancy, metformin at eGFR <30, statin during lactation, NSAID at eGFR <60). Returns `{ok, verified_claims, unverified_claims, uncovered_flags, safety_warnings}`. | `app/pipeline/s7_verify.py` |

Every API response includes a `pipeline` field containing the duration, summary, SQL, validation result, model prompt, and the verification report for each stage. The frontend displays this under "How I got this" below each answer.

### Database (happy path: all 4 hospitals use PostgreSQL with identical schemas)

```
uw_medicine ─┐
swedish ─────┤  postgres_fdw     ┌─ agent_hub (central hub)
evergreen ───┼─────────────────► │  uw.* / swedish.* / evergreen.* / vmason.*   ← foreign tables
virginia_mason┘                   │  hub.hospitals      hospital directory
                                  │  hub.ref_population reference population (synthetic)
                                  └  hub.percentile()   percentile function
```

- Each hospital database has the same `ehr` schema containing: `patients`, `encounters`, `observations`, `diagnoses`, `medications`, `social_history`.
- The central hub uses `IMPORT FOREIGN SCHEMA` to mount them as `uw.*`, `swedish.*`, etc., so a single SQL query can span all 4 databases.
- If a hospital uses a different database engine: SQL Server uses Linked Server, Oracle uses DB Link, MySQL can be mounted via `mysql_fdw`.
- The API connects using the read-only role `agent_reader`; the central hub connects to hospital databases using the read-only role `hospital_reader`.

---

## Running

### Option 1: Docker (recommended)

```bash
docker compose up --build
# Open http://localhost:8000
```

On first startup, all 4 hospital databases and the central hub are created and seeded automatically. To reset the data, run `docker compose down -v`.

### Option 2: Local PostgreSQL 16 (no Docker)

Requires PostgreSQL 16 (with `postgres_fdw`) installed locally, and the setup script must be run as a superuser:

```bash
# 1. Create databases (hub connects to hospitals via unix socket; local pg_hba must have trust for local)
PGHOST=/var/run/postgresql PGUSER=postgres FDW_HOST=/var/run/postgresql bash db/setup.sh

# 2. Start the API
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL="postgresql://agent_reader:agent_reader@localhost:5432/agent_hub"
uvicorn app.main:app --reload --port 8000
```

### Tests

```bash
pytest -q     # 16 tests: SQL validation blocking, cross-hospital identity matching, data merging, 6 question intents
```

---

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | EHR page with agent component, pre-populated with real query data on load |
| GET | `/api/health` | Database and schema vector index status |
| GET | `/api/patients/{mrn}/context` | Data for the Indicators and Sources pages: raw data, sources, merged findings, diagnostic report |
| GET | `/api/patients/{mrn}/report` | Diagnostic report only |
| POST | `/api/agent/chat` | Follow-up questions. Request body: `{"messages":[{"role":"user","content":"..."}],"mrn":"004417285"}` |

```bash
curl -s localhost:8000/api/agent/chat -H 'content-type: application/json' \
  -d '{"messages":[{"role":"user","content":"Why is she so tired?"}],"mrn":"004417285"}'
```

Returns: `{reply, citations, intent, pipeline:[6 stages]}`

Question intents recognized by the model:

| Intent | Example question |
|---|---|
| fatigue | Why is she so tired? |
| outside | What changed at outside hospitals? |
| metabolic | Explain metabolic syndrome criteria |
| cv | What is her cardiovascular risk? |
| plan | Draft an assessment & plan |
| lookup | Ask about a specific indicator, e.g. "ldl trend" — resolved via vector search |
| summary | Returned when none of the above match |

---

## Switching to a Real Claude Model

Only `app/llm.py` needs to change. Write a new class with the same `call(task, prompt, **inputs)` method: send `prompt` to the model, parse the returned JSON, and put it in `LLMResult.output`. Then replace the `llm` instance at the bottom of the file with your class.

Required output fields per task:

| task | returns |
|---|---|
| `route` | `{intent, retrieval_query}` |
| `filter_schema` | `{intent, codes, tables, reason}` |
| `write_sql` | `{queries:[{name, purpose, sql}]}` |
| `summarize` | `{reply, citations}` |
| `report` | `{lead, conditions, steps, findings}` |

SQL produced by a real model still passes through stage ④ validation, and generated prose still passes through stage ⑦ verification — both layers are deterministic and do not need to change when the LLM is swapped.

## Adding a Hospital

1. Create a new database, run `db/sql/hospital_schema.sql`, and import the hospital's data.
2. In `agent_hub`, run in order: `CREATE SERVER`, `CREATE USER MAPPING`, `CREATE SCHEMA xxx`, `IMPORT FOREIGN SCHEMA ehr FROM SERVER ... INTO xxx`, then insert a row into `hub.hospitals`.
3. Add the schema name to `ALLOWED_SCHEMAS` in `s4_validate.py`.

## Directory

```
app/
  main.py               FastAPI routes, serves the frontend page, injects startup data
  llm.py                LLM interface
  mock_responses.py     Model answers and reports (numbers come from real queries)
  sql_templates.py      SQL shapes generated by the SQL model
  vector_index.py       Schema vector index (hash bag-of-words + character trigrams, swappable with pgvector)
  facts.py              Query results → merged patient view + derived calculations
  clinical.py           BMI, blood pressure staging, eGFR (CKD-EPI 2021), transferrin saturation, metabolic syndrome, AHA PREVENT
  frontend_adapter.py   Transforms data into the format expected by window.Herbeat on the frontend
  catalog.py            Indicator codes, display names, search synonyms
  pipeline/             Stages s1 – s7 (s7 = deterministic verifier: facts + coverage + safety)
  static/index.html     Frontend page (same as the artifact; replaced with real data when served by the backend)
db/
  setup.sh              Creates all 4 hospital databases + central hub
  init/00_setup.sh      Called automatically on first Docker startup
  sql/                  Schemas, per-hospital seed data, central hub (fdw, reference population, percentile function)
tests/                  pytest
```
