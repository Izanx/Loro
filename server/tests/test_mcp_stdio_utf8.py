"""The MCP bridge talks UTF-8 whatever the system encoding is (Windows: cp1252) and survives a failing call."""
from __future__ import annotations

import io
import json
import sys
import unittest
from unittest import mock

from loro_api import mcp_server


def _stream_pair(requests: list[dict]) -> tuple[io.TextIOWrapper, io.BytesIO, io.TextIOWrapper]:
    raw_in = io.BytesIO("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in requests).encode("utf-8"))
    raw_out = io.BytesIO()
    # What Windows hands over: text streams in cp1252.
    return io.TextIOWrapper(raw_in, encoding="cp1252"), raw_out, io.TextIOWrapper(raw_out, encoding="cp1252")


class StdioUtf8Tests(unittest.TestCase):
    def test_a_reply_with_characters_outside_cp1252_is_written_as_utf8(self) -> None:
        stdin, raw_out, stdout = _stream_pair([{"jsonrpc": "2.0", "id": 1, "method": "tools/call"}])
        reply = {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "a → b ≤ c × d orquestación"}]}}
        with mock.patch.object(sys, "stdin", stdin), mock.patch.object(sys, "stdout", stdout), \
                mock.patch.object(mcp_server, "load_grant", return_value={}), \
                mock.patch.object(mcp_server, "handle", return_value=reply):
            self.assertEqual(mcp_server.serve("grant.json"), 0)
        sys.stdout.flush() if False else None
        stdout.flush()
        written = raw_out.getvalue().decode("utf-8")
        self.assertEqual(json.loads(written)["result"]["content"][0]["text"], "a → b ≤ c × d orquestación")
        self.assertNotIn("\r", written)

    def test_a_request_in_utf8_is_read_without_mojibake(self) -> None:
        seen: list[dict] = []
        stdin, _raw, stdout = _stream_pair([{"jsonrpc": "2.0", "id": 7, "method": "x", "params": {"t": "comité → ok"}}])
        with mock.patch.object(sys, "stdin", stdin), mock.patch.object(sys, "stdout", stdout), \
                mock.patch.object(mcp_server, "load_grant", return_value={}), \
                mock.patch.object(mcp_server, "handle", side_effect=lambda m, g: seen.append(m)):
            mcp_server.serve("grant.json")
        self.assertEqual(seen[0]["params"]["t"], "comité → ok")

    def test_a_failing_call_answers_with_an_error_and_the_bridge_goes_on(self) -> None:
        stdin, raw_out, stdout = _stream_pair([{"jsonrpc": "2.0", "id": 1, "method": "a"}, {"jsonrpc": "2.0", "id": 2, "method": "b"}])
        def handle(message: dict, grant: dict) -> dict:
            if message["id"] == 1:
                raise RuntimeError("boom")
            return {"jsonrpc": "2.0", "id": 2, "result": {}}
        with mock.patch.object(sys, "stdin", stdin), mock.patch.object(sys, "stdout", stdout), \
                mock.patch.object(mcp_server, "load_grant", return_value={}), mock.patch.object(mcp_server, "handle", handle):
            self.assertEqual(mcp_server.serve("grant.json"), 0)
        stdout.flush()
        lines = [json.loads(x) for x in raw_out.getvalue().decode("utf-8").splitlines()]
        self.assertEqual(lines[0]["error"]["code"], -32603)
        self.assertEqual(lines[1]["id"], 2)


if __name__ == "__main__":
    unittest.main()
