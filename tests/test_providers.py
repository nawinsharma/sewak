import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from sewak import providers
from sewak.providers import ProviderError, split, strip_thinking


def test_split_vendor_and_model():
    assert split("claude-opus-5-5") == ("anthropic", "claude-opus-5-5")
    assert split("anthropic:claude-sonnet-5-5") == ("anthropic", "claude-sonnet-5-5")
    assert split("openai:gpt-x") == ("openai", "gpt-x")
    assert split("Gemini:gemini-x") == ("gemini", "gemini-x")
    assert split("ollama:qwen2.5vl:3b") == ("ollama", "qwen2.5vl:3b")  # model tag keeps its colon
    assert split("local:my-model") == ("local", "my-model")


def test_strip_thinking_across_chunk_boundaries():
    chunks = ["<thi", "nk>click 1 2\nmaybe</th", "ink>\npress cmd+t\n", "done \"ok\""]
    assert "".join(strip_thinking(iter(chunks))) == "\npress cmd+t\ndone \"ok\""
    assert "".join(strip_thinking(iter(["a <", "b> c"]))) == "a <b> c"  # not a think tag
    assert "".join(strip_thinking(iter(["<think>never closed click 1 2"]))) == ""


def test_missing_key_is_a_clear_error(monkeypatch):
    for var in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(ProviderError, match="OPENAI_API_KEY"):
        list(providers.stream("openai:x", "sys", [("text", "hi")]))
    with pytest.raises(ProviderError, match="GEMINI_API_KEY"):
        list(providers.stream("gemini:x", "sys", [("text", "hi")]))


def test_unreachable_local_server_is_a_clear_error():
    with pytest.raises(ProviderError, match="cannot reach"):
        list(providers.stream("local:x", "sys", [("text", "hi")], base_url="http://127.0.0.1:9/v1"))


class FakeOpenAI(BaseHTTPRequestHandler):
    """Streams a chat completion in OpenAI's server-sent-events format, like Ollama or LM Studio."""

    seen: dict = {}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOpenAI.seen = {"path": self.path, "body": body, "auth": self.headers.get("Authorization")}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for piece in ["<think>click 9 9</think>", "press cmd", "+t\n", 'done "opened"']:
            chunk = {"id": "1", "object": "chat.completion.chunk", "created": 0, "model": body["model"],
                     "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *args):
        pass


def test_openai_compatible_end_to_end():
    server = HTTPServer(("127.0.0.1", 0), FakeOpenAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/v1"
        parts = [("image", "QUJD"), ("text", "Task: new tab")]
        text = "".join(providers.stream("local:vision-model", "SYSTEM", parts, base_url=url))
    finally:
        server.shutdown()
    assert text == 'press cmd+t\ndone "opened"'  # thinking stripped, chunks joined
    seen = FakeOpenAI.seen
    assert seen["path"] == "/v1/chat/completions"
    assert seen["body"]["model"] == "vision-model" and seen["body"]["stream"] is True
    system, user = seen["body"]["messages"]
    assert system == {"role": "system", "content": "SYSTEM"}
    assert user["content"][0] == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}
    assert user["content"][1] == {"type": "text", "text": "Task: new tab"}
