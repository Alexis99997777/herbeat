"""Herbeat as an MCP client.

At startup (or on first use), connect to every server declared in
`config.EXTERNAL_MCP_SERVERS`, fetch its tool list, and cache the schemas.
The agentic loop merges these with its internal TOOL_SCHEMAS; when the LLM
picks an external tool, we route the call through this module.

Transport support:
  - stdio: spin up a subprocess with command+args, talk via stdin/stdout
  - http:  not implemented in v1 (add when a real external server shows up)

Design notes:
  - Tool names are namespaced as `<server_name>__<tool>` so an external
    `run_sql` cannot collide with ours.
  - One persistent subprocess per external server; keep it alive for the life
    of the FastAPI process. Reconnect on failure.
  - All MCP calls are async (the SDK is async-first). We run them from the
    sync LangGraph nodes via `asyncio.run_coroutine_threadsafe` on a shared
    event loop that lives in a background thread — see `_runner`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
from dataclasses import dataclass, field
from typing import Any

from .. import config

log = logging.getLogger("herbeat.mcp.client")

_NAMESPACE_SEP = "__"


@dataclass
class _ServerConn:
    name: str
    tools: list[dict] = field(default_factory=list)   # OpenAI-style schemas (namespaced)
    session: Any = None                               # mcp.ClientSession
    _exit_stack: Any = None                           # AsyncExitStack owning the connection


_servers: dict[str, _ServerConn] = {}
_loop: asyncio.AbstractEventLoop | None = None
_loop_thread: threading.Thread | None = None
_init_done = threading.Event()


# --- event-loop plumbing (sync callers → async MCP) --------------------------

def _ensure_loop() -> asyncio.AbstractEventLoop:
    """Start a background event loop on first use. All MCP I/O runs on it.

    LangGraph nodes are synchronous functions; submitting coroutines onto a
    dedicated loop lets them wait with .result() without blocking FastAPI's
    main loop or fighting for it."""
    global _loop, _loop_thread
    if _loop is not None:
        return _loop
    _loop = asyncio.new_event_loop()

    def _run():
        asyncio.set_event_loop(_loop)
        _loop.run_forever()

    _loop_thread = threading.Thread(target=_run, name="mcp-loop", daemon=True)
    _loop_thread.start()
    return _loop


def _submit(coro) -> Any:
    loop = _ensure_loop()
    fut = asyncio.run_coroutine_threadsafe(coro, loop)
    return fut.result()


# --- connection lifecycle ----------------------------------------------------

async def _connect_stdio(spec: dict) -> _ServerConn:
    """Spawn a subprocess and open a stdio MCP session against it."""
    from contextlib import AsyncExitStack
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    name = spec["name"]
    params = StdioServerParameters(
        command=spec["command"],
        args=spec.get("args", []),
        env=spec.get("env"),
    )
    stack = AsyncExitStack()
    read, write = await stack.enter_async_context(stdio_client(params))
    session = await stack.enter_async_context(ClientSession(read, write))
    await session.initialize()
    listed = await session.list_tools()
    tools = []
    for t in listed.tools:
        tools.append({
            "type": "function",
            "function": {
                "name":        f"{name}{_NAMESPACE_SEP}{t.name}",
                "description": t.description or "",
                "parameters":  t.inputSchema or {"type": "object", "properties": {}},
            },
        })
    log.info("MCP server '%s' connected, %d tool(s): %s", name, len(tools),
             ", ".join(t["function"]["name"] for t in tools))
    return _ServerConn(name=name, tools=tools, session=session, _exit_stack=stack)


async def _bootstrap() -> None:
    specs = config.EXTERNAL_MCP_SERVERS or []
    if not specs:
        log.info("no EXTERNAL_MCP_SERVERS configured; MCP client idle")
        return
    for spec in specs:
        try:
            transport = spec.get("transport", "stdio")
            if transport == "stdio":
                conn = await _connect_stdio(spec)
            else:
                log.warning("transport %r not implemented, skipping server %s",
                            transport, spec.get("name"))
                continue
            _servers[conn.name] = conn
        except Exception as e:  # noqa: BLE001  — one bad server must not break the others
            log.warning("failed to connect MCP server %s: %s", spec.get("name"), e)


def ensure_started() -> None:
    """Idempotent, sync. First call starts the event loop and connects every
    configured server. Later calls are no-ops. Safe to call from request
    handlers."""
    if _init_done.is_set():
        return
    try:
        _submit(_bootstrap())
    finally:
        _init_done.set()


# --- public API --------------------------------------------------------------

def external_tool_schemas() -> list[dict]:
    """Return OpenAI-style function schemas for every connected external tool
    (namespaced names). Idempotently bootstraps on first call."""
    ensure_started()
    out: list[dict] = []
    for conn in _servers.values():
        out.extend(conn.tools)
    return out


def is_external(tool_name: str) -> bool:
    return _NAMESPACE_SEP in tool_name and tool_name.split(_NAMESPACE_SEP, 1)[0] in _servers


def call_external(tool_name: str, arguments: dict) -> dict:
    """Route a namespaced tool call to the right external server. Returns a
    plain dict ({'content': str} on success, {'error': str} on failure)."""
    if _NAMESPACE_SEP not in tool_name:
        return {"error": f"not an external tool: {tool_name}"}
    server_name, bare = tool_name.split(_NAMESPACE_SEP, 1)
    conn = _servers.get(server_name)
    if conn is None:
        return {"error": f"MCP server {server_name!r} not connected"}

    async def _call():
        resp = await conn.session.call_tool(bare, arguments or {})
        # MCP returns a list of content parts. Concatenate text parts; attach
        # the raw list for downstream inspection.
        chunks = []
        for part in getattr(resp, "content", []) or []:
            if getattr(part, "type", None) == "text":
                chunks.append(part.text)
            else:
                chunks.append(str(part))
        return {"content": "\n".join(chunks), "isError": getattr(resp, "isError", False)}

    try:
        return _submit(_call())
    except Exception as e:  # noqa: BLE001  — external errors must not kill the agent loop
        log.warning("external call %s failed: %s", tool_name, e)
        return {"error": f"{type(e).__name__}: {str(e)[:200]}"}


def shutdown() -> None:
    """Close every external connection. Called on process exit; also useful in
    tests."""
    async def _close_all():
        for conn in list(_servers.values()):
            try:
                if conn._exit_stack is not None:
                    await conn._exit_stack.aclose()
            except Exception:  # noqa: BLE001
                log.debug("error closing MCP server %s", conn.name, exc_info=True)
        _servers.clear()

    if _loop is not None and _loop.is_running():
        try:
            _submit(_close_all())
        except Exception:  # noqa: BLE001
            pass
