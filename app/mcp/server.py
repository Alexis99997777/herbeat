"""Herbeat as an MCP server (stdio transport).

Exposes `search_schema`, `run_sql`, `search_reports`, and `answer_data_lookup`
over the Model Context Protocol so external clients — another UW service,
Claude Desktop, a different agent framework — can use Herbeat's capabilities
without having to speak our custom HTTP endpoints.

Runtime:
    python -m app.mcp.server

The in-process agentic loop keeps calling `app.pipeline.tools.handle()`
directly; this file is only the external surface. It stays thin — all the
real logic still lives in `pipeline.tools`.

Session identity: MCP tool calls are stateless by design, so every tool
schema exposed here takes `patient_id` as a required argument. The caller
is responsible for passing the right one; enforcement of "which patient_id
is this consumer authorised to query" is outside this file's scope and
belongs in the auth layer that fronts the MCP transport in production.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging

from ..pipeline import tools as tools_mod

log = logging.getLogger("herbeat.mcp.server")


def _public_schemas() -> list[dict]:
    """Our in-process TOOL_SCHEMAS treat patient_id as ambient context. For
    external consumers we have to promote it to an explicit parameter."""
    out = []
    for t in tools_mod.TOOL_SCHEMAS:
        spec = copy.deepcopy(t["function"])
        params = spec.setdefault("parameters", {"type": "object", "properties": {}})
        props = params.setdefault("properties", {})
        if "patient_id" not in props:
            props["patient_id"] = {
                "type": "string",
                "description": "Canonical portal patient_id this call is scoped to. Required.",
            }
            required = params.setdefault("required", [])
            if "patient_id" not in required:
                required.append("patient_id")
        out.append(spec)

    # answer_data_lookup is a convenience high-level tool for consumers that
    # want "run the whole SQL pipeline for this question" in one call.
    out.append({
        "name": "answer_data_lookup",
        "description": (
            "Run the full structured SQL pipeline for one question about a patient "
            "and return a reply with citations. Equivalent to the standard chat "
            "lane. Use for straightforward data-lookup questions where multi-step "
            "reasoning isn't needed."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "question":   {"type": "string", "description": "The clinician's question."},
                "patient_id": {"type": "string", "description": "Canonical portal patient_id."},
            },
            "required": ["question", "patient_id"],
        },
    })
    return out


async def _run_async() -> None:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    import mcp.types as types

    server = Server("herbeat")

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return [
            types.Tool(name=s["name"], description=s["description"],
                       inputSchema=s["parameters"])
            for s in _public_schemas()
        ]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
        try:
            if name == "answer_data_lookup":
                out = tools_mod.answer_data_lookup(
                    question=arguments.get("question", ""),
                    patient_id=arguments.get("patient_id", ""),
                )
                # Trim the huge pipeline trace — external consumers want the answer
                # text; trace is a Herbeat-internal debug artefact.
                answer = out.get("answer") or {}
                payload = {"reply": answer.get("reply", ""),
                           "citations": answer.get("citations", []),
                           "verification": (out.get("verification") or {}).get("summary", "")}
            else:
                patient_id = (arguments or {}).pop("patient_id", "") or ""
                result, _trace = tools_mod.handle(name, arguments or {}, ctx={"patient_id": patient_id})
                payload = result
        except Exception as e:  # noqa: BLE001  — MCP must return a textual error, not crash the transport
            log.exception("call_tool %s failed", name)
            payload = {"error": f"{type(e).__name__}: {str(e)[:200]}"}

        return [types.TextContent(type="text", text=json.dumps(payload, default=str))]

    log.info("Herbeat MCP server starting on stdio (%d tool(s))", len(_public_schemas()))
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        asyncio.run(_run_async())
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
