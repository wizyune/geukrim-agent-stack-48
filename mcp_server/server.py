"""Minimal, standards-compliant MCP server over stdio (JSON-RPC 2.0).

Implements the Model Context Protocol revision 2025-06-18 for the parts this
project needs: ``initialize``, ``tools/list``, ``tools/call``,
``resources/list``, ``resources/read`` and ``ping``. Messages are newline
delimited JSON on stdin/stdout; logs go to stderr only.
"""

from __future__ import annotations

import json
import sys
import traceback
from typing import IO, Any, Callable

from . import PROTOCOL_VERSION, SERVER_NAME, __version__
from . import tools as tools_module

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

INSTRUCTIONS = (
    "Ilnaru Voice & JobFit agent tools. Start with search_accessible_jobs (pass a disability_type and "
    "work_mode='remote' for voice-first job seeking), then evaluate_job_fit for a shortlist, "
    "get_accommodation_guide for the adjustments a role needs, and format_voice_briefing to produce a "
    "screen-reader- and TTS-ready summary. All data is a 2026-12 capture of public postings; apply through "
    "the original posting linked in each result."
)


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


class McpServer:
    """Transport-independent request handler (the stdio loop is :meth:`serve`)."""

    def __init__(self, today: Any = None, tool_caller: Callable[..., dict[str, Any]] = tools_module.call_tool):
        self.client_info: dict[str, Any] | None = None
        self.initialized = False
        self._today = today
        self._call_tool = tool_caller

    # ------------------------------------------------------------------ protocol
    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Handle one decoded message; return a response, or None for notifications."""
        if not isinstance(message, dict):
            return _error(None, INVALID_REQUEST, "Request must be a JSON object")
        request_id = message.get("id")
        method = message.get("method")
        is_notification = "id" not in message

        if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
            if is_notification:
                return None
            return _error(request_id, INVALID_REQUEST, "Expected a JSON-RPC 2.0 request with a method")

        params = message.get("params") or {}
        try:
            result = self._dispatch(method, params)
        except KeyError:
            if is_notification:
                return None
            return _error(request_id, METHOD_NOT_FOUND, f"Method not found: {method}")
        except ValueError as exc:
            if is_notification:
                return None
            return _error(request_id, INVALID_PARAMS, str(exc))
        except Exception:  # noqa: BLE001 - a tool bug must not kill the session
            traceback.print_exc(file=sys.stderr)
            if is_notification:
                return None
            return _error(request_id, INTERNAL_ERROR, "Internal error while handling the request")

        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _dispatch(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            self.client_info = params.get("clientInfo") or {}
            self.initialized = True
            return {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {"name": SERVER_NAME, "title": "Ilnaru Voice & JobFit MCP Agent", "version": __version__},
                "instructions": INSTRUCTIONS,
            }
        if method in ("notifications/initialized", "initialized"):
            self.initialized = True
            return {}
        if method == "ping":
            return {}
        if method == "logging/setLevel":
            return {}
        if method == "tools/list":
            return {"tools": tools_module.TOOLS}
        if method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str):
                raise ValueError("tools/call requires a string 'name'")
            if name not in tools_module.TOOL_NAMES:
                raise KeyError(name)
            arguments = params.get("arguments") or {}
            return self._call_tool(name, arguments, self._today)
        if method == "resources/list":
            return {"resources": tools_module.resources()}
        if method == "resources/read":
            uri = params.get("uri")
            if not isinstance(uri, str):
                raise ValueError("resources/read requires a string 'uri'")
            return tools_module.read_resource(uri)
        if method == "prompts/list":
            return {"prompts": []}
        raise KeyError(method)

    # ---------------------------------------------------------------------- stdio
    def serve(self, stdin: IO[str] | None = None, stdout: IO[str] | None = None) -> None:
        stdin = stdin or sys.stdin
        stdout = stdout or sys.stdout
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                self._write(stdout, _error(None, PARSE_ERROR, f"Parse error: {exc.msg}"))
                continue
            if isinstance(message, list):  # JSON-RPC batch (legacy clients)
                responses = [r for r in (self.handle(item) for item in message) if r is not None]
                if responses:
                    self._write(stdout, responses)
                continue
            response = self.handle(message)
            if response is not None:
                self._write(stdout, response)

    @staticmethod
    def _write(stdout: IO[str], payload: Any) -> None:
        stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        stdout.flush()


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    server = McpServer()
    try:
        server.serve()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
