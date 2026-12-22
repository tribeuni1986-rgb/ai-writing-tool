"""Gemini API の代わりになる模擬サーバー。テストは本物の API に接続しない。"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


def text_event(text: str) -> dict:
    return {"event_type": "step.delta", "index": 0, "delta": {"type": "text", "text": text}}


def completed_event(status: str = "completed") -> dict:
    return {"event_type": "interaction.completed", "interaction": {"id": "x", "status": status}}


class FakeGemini:
    def __init__(self):
        self.requests: list[dict] = []
        self.http_status = 200
        self.error_body: dict = {}
        self.events: list[dict] | None = None  # None なら「生成文N」を返す


@pytest.fixture
def gemini(monkeypatch):
    fake = FakeGemini()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            fake.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(fake.http_status)
            if fake.http_status != 200:
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(fake.error_body).encode())
                return
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            events = fake.events
            if events is None:
                events = [text_event("生成文"), text_event(str(len(fake.requests))), completed_event()]
            for event in events:
                self.wfile.write(
                    f"event: {event['event_type']}\ndata: {json.dumps(event)}\n\n".encode()
                )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")  # .env の本物のキーより優先される
    yield fake
    server.shutdown()
    server.server_close()
