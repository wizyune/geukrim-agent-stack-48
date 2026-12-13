"""Ilnaru Voice & JobFit MCP Agent — reference MCP server (stdlib only).

The package exposes:

* a JSON-RPC 2.0 / MCP stdio server (:mod:`mcp_server.server`),
* a deterministic, explainable JobFit model (:mod:`mcp_server.scoring`),
* the ilnaru accessible-jobs catalog (:mod:`mcp_server.catalog`),
* tool implementations and JSON Schemas (:mod:`mcp_server.tools`).

It has no third-party dependencies, so it runs on any Python 3.10+ host.
"""

__version__ = "1.0.0"
SERVER_NAME = "ilnaru-jobfit-mcp"
PROTOCOL_VERSION = "2025-06-18"
