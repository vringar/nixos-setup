"""Offline smoke tests for the packaged feel-mcp-server.

Run by the package's installCheck, so a version skew between the server, mcp
and httpx fails the build instead of surfacing when Claude starts the server.
Upstream's own suite is not used: most of it calls the live FEEL API, which the
build sandbox does not have.

    python smoke_test.py /path/to/bin/feel-mcp-server
"""

import asyncio
import importlib
import json
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

TOOLS = {"feel_validate_expression", "feel_batch_test", "feel_debug_components"}
SERVER_BIN = None


class FakeFeelApi(BaseHTTPRequestHandler):
    """Stands in for the FEEL playground: echoes the expression, or fails on cue."""

    requests: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeFeelApi.requests.append(body)
        if body["expression"] == "boom":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"Internal Server Error")
            return
        payload = json.dumps({"result": "42", "error": None, "warnings": []}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class StdioHandshake(unittest.TestCase):
    """The installed executable speaks MCP over stdio and lists its tools."""

    def rpc(self, proc, message):
        proc.stdin.write(json.dumps(message) + "\n")
        proc.stdin.flush()
        if "id" in message:
            return json.loads(proc.stdout.readline())

    def test_initialize_and_list_tools(self):
        proc = subprocess.Popen(
            [SERVER_BIN],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        try:
            init = self.rpc(
                proc,
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "smoke", "version": "0"},
                    },
                },
            )
            self.assertEqual(init["result"]["serverInfo"]["name"], "feel-validator")
            self.rpc(proc, {"jsonrpc": "2.0", "method": "notifications/initialized"})
            listed = self.rpc(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            self.assertEqual({t["name"] for t in listed["result"]["tools"]}, TOOLS)
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)
            proc.stdout.close()


class ToolsAgainstFakeApi(unittest.TestCase):
    """Tools reach the API through the packaged httpx and report what it says."""

    @classmethod
    def setUpClass(cls):
        cls.httpd = HTTPServer(("127.0.0.1", 0), FakeFeelApi)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        # importlib, not `from feel_mcp_server import main`: the package's
        # __init__ re-exports the main() function under that name.
        main = importlib.import_module("feel_mcp_server.main")
        cls.main = main
        cls.original_url = main.api_client.base_url
        main.api_client.base_url = f"http://127.0.0.1:{cls.httpd.server_port}/evaluate"

    @classmethod
    def tearDownClass(cls):
        cls.main.api_client.base_url = cls.original_url
        cls.httpd.shutdown()

    def call(self, name, arguments):
        result = asyncio.run(self.main.mcp.call_tool(name, arguments))
        text = "".join(c.text for c in result.content if hasattr(c, "text"))
        return json.loads(text)

    def test_validate_expression_reports_the_api_result(self):
        out = self.call(
            "feel_validate_expression",
            {"expression": "a + b", "context": {"a": 40, "b": 2}, "expected_result": "42"},
        )
        self.assertEqual(FakeFeelApi.requests[-1]["expression"], "a + b")
        self.assertEqual(FakeFeelApi.requests[-1]["context"], {"a": 40, "b": 2})
        self.assertIn("42", json.dumps(out))

    def test_http_failure_is_reported_not_raised(self):
        out = self.call("feel_validate_expression", {"expression": "boom", "context": {}})
        self.assertIn("500", json.dumps(out))


if __name__ == "__main__":
    SERVER_BIN = sys.argv.pop(1)
    unittest.main()
