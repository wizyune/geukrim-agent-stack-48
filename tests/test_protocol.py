"""Protocol tests: a real MCP session over stdio and in-process handling."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mcp_server.server import McpServer  # noqa: E402

INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {"roots": {"listChanged": False}},
        "clientInfo": {"name": "unittest", "version": "1.0.0"},
    },
}


def call(server: McpServer, method: str, params: dict | None = None, request_id: int = 99) -> dict:
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    response = server.handle(message)
    assert response is not None
    return response


class TestInProcess(unittest.TestCase):
    def setUp(self) -> None:
        self.server = McpServer()

    def test_initialize(self) -> None:
        result = call(self.server, "initialize", INIT["params"])["result"]
        self.assertEqual(result["protocolVersion"], "2025-06-18")
        self.assertEqual(result["serverInfo"]["name"], "ilnaru-jobfit-mcp")
        self.assertIn("tools", result["capabilities"])
        self.assertIn("search_accessible_jobs", result["instructions"])

    def test_notification_has_no_response(self) -> None:
        self.assertIsNone(self.server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_ping(self) -> None:
        self.assertEqual(call(self.server, "ping")["result"], {})

    def test_tools_list_shape(self) -> None:
        tools = call(self.server, "tools/list")["result"]["tools"]
        self.assertEqual(len(tools), 5)
        names = {tool["name"] for tool in tools}
        self.assertEqual(
            names,
            {
                "search_accessible_jobs",
                "evaluate_job_fit",
                "get_accommodation_guide",
                "format_voice_briefing",
                "get_job_detail",
            },
        )
        for tool in tools:
            self.assertTrue(tool["description"])
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertTrue(tool["annotations"]["readOnlyHint"])

    def test_tools_call_search(self) -> None:
        response = call(
            self.server,
            "tools/call",
            {"name": "search_accessible_jobs", "arguments": {"disability_type": "visual", "work_mode": "remote", "limit": 3}},
        )
        result = response["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["content"][0]["type"], "text")
        data = result["structuredContent"]
        self.assertLessEqual(len(data["jobs"]), 3)
        self.assertTrue(all(job["work_mode"] == "remote" for job in data["jobs"]))
        self.assertEqual(data["jobs"], sorted(data["jobs"], key=lambda j: -j["accessibility_index"]))

    def test_tools_call_evaluate(self) -> None:
        response = call(
            self.server,
            "tools/call",
            {
                "name": "evaluate_job_fit",
                "arguments": {
                    "job_id": "kb-218136",
                    "user_profile": {"disability_type": "visual", "assistive_tech": ["screen_reader"]},
                },
            },
        )
        data = response["result"]["structuredContent"]
        self.assertEqual(data["job"]["job_id"], "kb-218136")
        self.assertGreaterEqual(data["score"], 70)
        self.assertEqual(len(data["dimensions"]), 6)
        self.assertEqual(sum(d["weight"] for d in data["dimensions"]), 100)

    def test_unknown_method(self) -> None:
        response = call(self.server, "does/not/exist")
        self.assertEqual(response["error"]["code"], -32601)

    def test_unknown_tool(self) -> None:
        response = call(self.server, "tools/call", {"name": "nope", "arguments": {}})
        self.assertEqual(response["error"]["code"], -32601)

    def test_unknown_job_is_tool_error_not_crash(self) -> None:
        response = call(
            self.server,
            "tools/call",
            {"name": "evaluate_job_fit", "arguments": {"job_id": "kb-000000", "user_profile": {"disability_type": "visual"}}},
        )
        result = response["result"]
        self.assertTrue(result["isError"])
        self.assertIn("Unknown job_id", result["content"][0]["text"])

    def test_missing_required_profile_field(self) -> None:
        response = call(
            self.server,
            "tools/call",
            {"name": "evaluate_job_fit", "arguments": {"job_id": "kb-218136", "user_profile": {}}},
        )
        self.assertTrue(response["result"]["isError"])

    def test_resources(self) -> None:
        resources = call(self.server, "resources/list")["result"]["resources"]
        uris = [r["uri"] for r in resources]
        self.assertIn("ilnaru://catalog", uris)
        self.assertIn("ilnaru://jobs/kb-218156", uris)
        read = call(self.server, "resources/read", {"uri": "ilnaru://jobs/kb-218156"})["result"]["contents"][0]
        self.assertIn("현대오토에버", read["text"])

    def test_parse_error_and_invalid_request(self) -> None:
        stdin = io.StringIO("{not json}\n" + json.dumps({"id": 7, "method": "ping"}) + "\n")
        stdout = io.StringIO()
        McpServer().serve(stdin, stdout)
        lines = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertEqual(lines[0]["error"]["code"], -32700)
        self.assertEqual(lines[1]["error"]["code"], -32600)


class TestStdioSubprocess(unittest.TestCase):
    """The shipped entry point must work as a real MCP stdio server."""

    def test_end_to_end(self) -> None:
        proc = subprocess.Popen(
            [sys.executable, "-m", "mcp_server"],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )
        try:
            messages = [
                INIT,
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "format_voice_briefing", "arguments": {"job_ids": ["kb-218156"], "language": "ko"}},
                },
            ]
            payload = "\n".join(json.dumps(m, ensure_ascii=False) for m in messages) + "\n"
            out, err = proc.communicate(payload, timeout=60)
        finally:
            if proc.poll() is None:
                proc.kill()
        self.assertEqual(err.strip(), "", f"server wrote to stderr: {err}")
        responses = [json.loads(line) for line in out.splitlines() if line.strip()]
        self.assertEqual([r["id"] for r in responses], [1, 2, 3])
        self.assertEqual(len(responses[1]["result"]["tools"]), 5)
        briefing = responses[2]["result"]["structuredContent"]
        self.assertIn("일나루 음성 브리핑", briefing["text"])
        self.assertGreater(briefing["est_speech_seconds"], 0)


if __name__ == "__main__":
    unittest.main()
