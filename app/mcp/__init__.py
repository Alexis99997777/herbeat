"""Model Context Protocol (MCP) integration.

Two complementary pieces live here:

  - server.py   Herbeat exposed AS an MCP server (so other UW apps,
                Claude Desktop, etc. can call our tools). Entry point:
                `python -m app.mcp.server` (stdio transport).
  - client.py   Herbeat AS an MCP client (so the agentic lane can pull in
                tools from external MCP servers — drug databases, radiology
                AI, UpToDate, etc.). Driven by EXTERNAL_MCP_SERVERS in config.

The in-process agentic loop still calls `app.pipeline.tools.handle()` directly
for internal tools (zero IPC overhead). MCP only kicks in at the two external
boundaries: when someone else uses us, and when we use someone else."""
