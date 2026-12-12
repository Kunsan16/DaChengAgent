"""Optional integration test using the real DSH runtime and synthetic localhost data."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import agent
from test_brief import Sample


class Messages(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(data)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def send(kind, **payload):
            event = json.dumps(dict(type=kind, **payload))
            self.wfile.write(f"event: {kind}\ndata: {event}\n\n".encode())

        message = dict(id="msg_1", type="message", role="assistant", model=agent.MODEL,
                       content=[], usage=dict(input_tokens=101, output_tokens=0,
                                              cache_read_input_tokens=20))
        send("message_start", message=message)
        send("content_block_start", index=0, content_block=dict(type="text", text=""))
        send("content_block_delta", index=0,
             delta=dict(type="text_delta", text=json.dumps(next(self.server.answers))))
        send("content_block_stop", index=0)
        send("message_delta", delta=dict(stop_reason="end_turn", stop_sequence=None),
             usage=dict(output_tokens=7))
        send("message_stop")


@unittest.skipUnless(os.environ.get("DACHENG_DSH_TEST") == "1", "enable local DSH runtime explicitly")
class RuntimeTest(Sample):
    def test_two_turns_without_tools(self):
        server = HTTPServer(("127.0.0.1", 0), Messages)
        self.addCleanup(server.server_close)
        server.requests = []
        server.answers = iter([dict(ids=[1]), dict(picks=[dict(
            id=1, title_zh="新工具", event="release", quote="新增离线运行功能",
            summary="工具支持离线使用。", why="可直接使用。")])])
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        with patch.dict(os.environ, DEEPSEEK_API_KEY="fake"), patch.object(
                agent, "ENDPOINT", f"http://127.0.0.1:{server.server_port}"), patch.object(
                agent, "LOCAL", self.root):
            picks = agent.select(self.db, {"topics": ["工具"]}, [], self.root / "meter.db",
                                 1, agent.invoke_dsh)
        self.assertEqual(picks[0]["id"], 1)
        self.assertEqual(len(server.requests), 2)
        for request in server.requests:
            self.assertFalse(request.get("tools"))
            self.assertNotIn("dsh_session_log", request)
            self.assertEqual(request["model"], agent.MODEL)
            self.assertEqual(request["thinking"]["type"], "disabled")
