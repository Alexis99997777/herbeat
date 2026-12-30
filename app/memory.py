"""Memory layer. Three concerns behind one swappable interface:

  short-term    conversation messages per (thread_id, mrn) — capped by max rounds
  scratchpad    per-thread dict for the current pipeline run — cleared each run
  long-term     per-patient facts cache keyed by (mrn, intent) — TTL-expired

The default backend is a thread-safe in-process dict. Swap to Postgres later by
writing another class with the same methods and assigning it to `store`.

Key rule: switching patient must open a new thread. We key short-term state by
(thread_id, mrn) so if a caller reuses a thread_id across patients by mistake,
the buckets are still separate.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict, is_dataclass
from dataclasses import dataclass, field
from typing import Any, Protocol

log = logging.getLogger("herbeat.memory")


@dataclass
class Message:
    role: str              # "user" | "assistant"
    content: str
    ts: float = field(default_factory=time.time)


@dataclass
class ThreadMemory:
    thread_id: str
    mrn: str
    messages: list[Message] = field(default_factory=list)
    scratchpad: dict = field(default_factory=dict)
    updated_at: float = field(default_factory=time.time)


class MemoryStore(Protocol):
    def load(self, thread_id: str, mrn: str) -> ThreadMemory: ...
    def append_message(self, thread_id: str, mrn: str, role: str, content: str) -> None: ...
    def write_scratch(self, thread_id: str, mrn: str, key: str, value: Any) -> None: ...
    def read_scratch(self, thread_id: str, mrn: str) -> dict: ...
    def clear_scratch(self, thread_id: str, mrn: str) -> None: ...
    def clear_thread(self, thread_id: str, mrn: str) -> None: ...
    def cache_facts(self, mrn: str, intent: str, facts: Any) -> None: ...
    def get_facts(self, mrn: str, intent: str) -> Any | None: ...


class InMemoryStore:
    def __init__(self, max_messages: int = 20, facts_ttl_s: int = 3600):
        self._threads: dict[tuple[str, str], ThreadMemory] = {}
        self._facts: dict[tuple[str, str], tuple[float, Any]] = {}
        self._lock = threading.RLock()
        self._max_messages = max_messages
        self._facts_ttl_s = facts_ttl_s

    def _get(self, thread_id: str, mrn: str) -> ThreadMemory:
        key = (thread_id, mrn)
        mem = self._threads.get(key)
        if mem is None:
            mem = ThreadMemory(thread_id=thread_id, mrn=mrn)
            self._threads[key] = mem
        return mem

    def load(self, thread_id: str, mrn: str) -> ThreadMemory:
        with self._lock:
            return self._get(thread_id, mrn)

    def append_message(self, thread_id: str, mrn: str, role: str, content: str) -> None:
        with self._lock:
            mem = self._get(thread_id, mrn)
            mem.messages.append(Message(role=role, content=content))
            if len(mem.messages) > self._max_messages:
                del mem.messages[: len(mem.messages) - self._max_messages]
            mem.updated_at = time.time()

    def write_scratch(self, thread_id: str, mrn: str, key: str, value: Any) -> None:
        with self._lock:
            self._get(thread_id, mrn).scratchpad[key] = value

    def read_scratch(self, thread_id: str, mrn: str) -> dict:
        with self._lock:
            return dict(self._get(thread_id, mrn).scratchpad)

    def clear_scratch(self, thread_id: str, mrn: str) -> None:
        with self._lock:
            key = (thread_id, mrn)
            if key in self._threads:
                self._threads[key].scratchpad = {}

    def clear_thread(self, thread_id: str, mrn: str) -> None:
        with self._lock:
            self._threads.pop((thread_id, mrn), None)

    def cache_facts(self, mrn: str, intent: str, facts: Any) -> None:
        with self._lock:
            self._facts[(mrn, intent)] = (time.time(), facts)

    def get_facts(self, mrn: str, intent: str) -> Any | None:
        with self._lock:
            entry = self._facts.get((mrn, intent))
            if entry is None:
                return None
            ts, facts = entry
            if time.time() - ts > self._facts_ttl_s:
                self._facts.pop((mrn, intent), None)
                return None
            return facts


def _jsonable(value: Any) -> str | None:
    """Best-effort serialization for scratchpad / facts cache. Returns the JSON
    string, or None if the value cannot be represented — callers skip rather
    than crash, since neither store is load-bearing yet."""
    try:
        if is_dataclass(value):
            value = asdict(value)
        return json.dumps(value, default=str)
    except (TypeError, ValueError) as e:
        log.warning("memory: value not serializable (%s); skipping", e)
        return None


class PostgresStore:
    """Backing store that persists messages/scratchpad/facts in Postgres under
    the agent_mem schema. See db/sql/agent_memory.sql for the DDL.

    Connections are opened per call with autocommit; fine for hackathon load.
    Swap to psycopg_pool.ConnectionPool if contention shows up."""

    def __init__(self, dsn: str, max_messages: int = 20, facts_ttl_s: int = 3600):
        self._dsn = dsn
        self._max_messages = max_messages
        self._facts_ttl_s = facts_ttl_s
        # Fail fast if the DB is unreachable so the caller can fall back.
        import psycopg
        self._psycopg = psycopg
        with psycopg.connect(dsn) as c:
            c.execute("SELECT 1")

    def _conn(self):
        from psycopg.rows import dict_row
        return self._psycopg.connect(self._dsn, row_factory=dict_row, autocommit=True)

    def load(self, thread_id: str, mrn: str) -> ThreadMemory:
        with self._conn() as c:
            rows = c.execute(
                "SELECT role, content, ts FROM agent_mem.messages "
                "WHERE thread_id=%s AND mrn=%s "
                "ORDER BY ts DESC, id DESC LIMIT %s",
                (thread_id, mrn, self._max_messages),
            ).fetchall()
            scratch_rows = c.execute(
                "SELECT key, value FROM agent_mem.scratchpad WHERE thread_id=%s AND mrn=%s",
                (thread_id, mrn),
            ).fetchall()
        msgs = [Message(role=r["role"], content=r["content"], ts=r["ts"].timestamp())
                for r in reversed(rows)]  # oldest-first for display
        scratch = {r["key"]: r["value"] for r in scratch_rows}
        return ThreadMemory(thread_id=thread_id, mrn=mrn, messages=msgs, scratchpad=scratch)

    def append_message(self, thread_id: str, mrn: str, role: str, content: str) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO agent_mem.messages (thread_id, mrn, role, content) VALUES (%s,%s,%s,%s)",
                (thread_id, mrn, role, content),
            )
            # Enforce the rolling cap: delete anything beyond the most recent N.
            c.execute(
                "DELETE FROM agent_mem.messages "
                "WHERE thread_id=%s AND mrn=%s AND id NOT IN ("
                "  SELECT id FROM agent_mem.messages "
                "  WHERE thread_id=%s AND mrn=%s "
                "  ORDER BY ts DESC, id DESC LIMIT %s)",
                (thread_id, mrn, thread_id, mrn, self._max_messages),
            )

    def write_scratch(self, thread_id: str, mrn: str, key: str, value: Any) -> None:
        payload = _jsonable(value)
        if payload is None:
            return
        with self._conn() as c:
            c.execute(
                "INSERT INTO agent_mem.scratchpad (thread_id, mrn, key, value) "
                "VALUES (%s, %s, %s, %s::jsonb) "
                "ON CONFLICT (thread_id, mrn, key) DO UPDATE "
                "SET value = EXCLUDED.value, updated_at = now()",
                (thread_id, mrn, key, payload),
            )

    def read_scratch(self, thread_id: str, mrn: str) -> dict:
        with self._conn() as c:
            rows = c.execute(
                "SELECT key, value FROM agent_mem.scratchpad WHERE thread_id=%s AND mrn=%s",
                (thread_id, mrn),
            ).fetchall()
        return {r["key"]: r["value"] for r in rows}

    def clear_scratch(self, thread_id: str, mrn: str) -> None:
        with self._conn() as c:
            c.execute(
                "DELETE FROM agent_mem.scratchpad WHERE thread_id=%s AND mrn=%s",
                (thread_id, mrn),
            )

    def clear_thread(self, thread_id: str, mrn: str) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM agent_mem.messages   WHERE thread_id=%s AND mrn=%s", (thread_id, mrn))
            c.execute("DELETE FROM agent_mem.scratchpad WHERE thread_id=%s AND mrn=%s", (thread_id, mrn))

    def cache_facts(self, mrn: str, intent: str, facts: Any) -> None:
        payload = _jsonable(facts)
        if payload is None:
            return
        with self._conn() as c:
            c.execute(
                "INSERT INTO agent_mem.facts_cache (mrn, intent, facts, cached_at) "
                "VALUES (%s, %s, %s::jsonb, now()) "
                "ON CONFLICT (mrn, intent) DO UPDATE "
                "SET facts = EXCLUDED.facts, cached_at = now()",
                (mrn, intent, payload),
            )

    def get_facts(self, mrn: str, intent: str) -> Any | None:
        with self._conn() as c:
            row = c.execute(
                "SELECT facts FROM agent_mem.facts_cache "
                "WHERE mrn=%s AND intent=%s "
                "  AND cached_at > now() - make_interval(secs => %s)",
                (mrn, intent, self._facts_ttl_s),
            ).fetchone()
        return row["facts"] if row else None


def _build_store() -> MemoryStore:
    """Pick the backend from env. Postgres init failure logs and falls back to
    in-memory so a dev without the DB up still boots."""
    from . import config
    backend = (getattr(config, "MEMORY_BACKEND", "in_memory") or "in_memory").lower()
    if backend == "postgres":
        dsn = getattr(config, "MEMORY_DATABASE_URL", "") or ""
        if not dsn:
            log.warning("MEMORY_BACKEND=postgres but MEMORY_DATABASE_URL is empty; using in-memory")
            return InMemoryStore()
        try:
            s = PostgresStore(dsn)
            log.info("memory backend: postgres")
            return s
        except Exception as e:  # noqa: BLE001
            log.warning("Postgres memory init failed (%s); using in-memory", e)
            return InMemoryStore()
    log.info("memory backend: in_memory")
    return InMemoryStore()


store: MemoryStore = _build_store()


def default_thread_id(mrn: str) -> str:
    """One thread per patient when the caller does not supply one — this makes
    'switch patient = new thread' the default without any frontend changes."""
    return f"mrn:{mrn}"
