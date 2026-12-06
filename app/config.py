import os

# Central hub database (postgres_fdw links to the 4 hospital databases).
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://agent_reader:agent_reader@localhost:5432/agent_hub")

# Hospital whose EHR the clinician is working in (matches hub.hospitals.code).
LOCAL_HOSPITAL = os.getenv("LOCAL_HOSPITAL", "uw")

# Default patient shown when the page opens.
DEFAULT_MRN = os.getenv("DEFAULT_MRN", "004417285")

# Mock LLM: simulated latency per call, in milliseconds (0 = instant).
MOCK_LLM_LATENCY_MS = int(os.getenv("MOCK_LLM_LATENCY_MS", "150"))

# Safety limits for generated SQL.
STATEMENT_TIMEOUT_MS = int(os.getenv("STATEMENT_TIMEOUT_MS", "5000"))
