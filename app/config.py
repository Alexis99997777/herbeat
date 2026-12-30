import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# UW Medicine portal database. Reads only portal.* and hub.*; the 4-hospital
# data is pre-materialised into portal by the ingestion step (central.sql).
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://agent_reader:agent_reader@localhost:5432/agent_hub")

# Default patient shown when the page opens. patient_id is the canonical
# portal id; DEFAULT_MRN stays as a legacy alias the chat endpoint accepts
# for dev.
DEFAULT_PATIENT_ID = os.getenv("DEFAULT_PATIENT_ID", "UW-A")
DEFAULT_MRN = os.getenv("DEFAULT_MRN", "U4827319")

# Mock LLM: simulated latency per call, in milliseconds (0 = instant).
MOCK_LLM_LATENCY_MS = int(os.getenv("MOCK_LLM_LATENCY_MS", "150"))

# Real LLM: routed through OpenRouter (OpenAI-compatible API). Leave
# ANTHROPIC_API_KEY empty to stay on MockLLM for every task; set it to switch
# stage-6 summarize to the real model (other stages still route through the
# mock until explicitly migrated). The env var names keep their ANTHROPIC_
# prefix for historical reasons — the key is actually an OpenRouter key and
# the models are OpenRouter model slugs (e.g. "anthropic/claude-sonnet-4.5").
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "anthropic/claude-sonnet-4.5")
ANTHROPIC_MAX_TOKENS = int(os.getenv("ANTHROPIC_MAX_TOKENS", "1024"))
# Cheap/fast model used by the Router to confirm ambiguous rule matches.
ANTHROPIC_ROUTER_MODEL = os.getenv("ANTHROPIC_ROUTER_MODEL", "anthropic/claude-haiku-4.5")
# Rule confidences below this trigger a Haiku confirmation call (when a key is set).
ROUTER_CONFIDENCE_THRESHOLD = float(os.getenv("ROUTER_CONFIDENCE_THRESHOLD", "0.6"))

# Agentic loop: how many tool-use rounds before we force an answer, and how
# many times the verifier can send the loop back to the agent on failure.
AGENTIC_MAX_ITERATIONS = int(os.getenv("AGENTIC_MAX_ITERATIONS", "6"))
AGENTIC_VERIFIER_RETRIES = int(os.getenv("AGENTIC_VERIFIER_RETRIES", "1"))

# Safety limits for generated SQL.
STATEMENT_TIMEOUT_MS = int(os.getenv("STATEMENT_TIMEOUT_MS", "5000"))

# External MCP servers the agentic loop can consume tools from. JSON list of
# {name, transport, command, args, env} — transport is "stdio" (command+args)
# or "http" (url). Empty default; add via env var when you want to surface
# external tools (drug interactions, imaging AI, UpToDate, etc.) to the agent.
# Example:
#   EXTERNAL_MCP_SERVERS='[{"name":"drugs","transport":"stdio","command":"python","args":["-m","mycompany.drug_mcp"]}]'
import json as _json
EXTERNAL_MCP_SERVERS = _json.loads(os.getenv("EXTERNAL_MCP_SERVERS", "[]"))

# Memory backend: "in_memory" (default, process-local dict) or "postgres"
# (persists to agent_mem schema via MEMORY_DATABASE_URL — see db/sql/agent_memory.sql).
# A failed Postgres init logs a warning and falls back to in-memory so dev still boots.
MEMORY_BACKEND = os.getenv("MEMORY_BACKEND", "in_memory")
MEMORY_DATABASE_URL = os.getenv(
    "MEMORY_DATABASE_URL",
    "postgresql://agent_writer:agent_writer@localhost:5432/agent_hub",
)
