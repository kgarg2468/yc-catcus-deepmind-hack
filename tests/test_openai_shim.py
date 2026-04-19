import json

from fastapi.testclient import TestClient

from bridge import openai_shim


class _FakeRouter:
    def __init__(self, result: tuple):
        self._r = result

    def complete(self, transcript=None, tools=None, messages=None, options=None):
        return self._r

    def destroy(self):
        pass


def test_models_endpoint():
    app = openai_shim.build_app(_FakeRouter(([], "")))
    with TestClient(app) as c:
        resp = c.get("/v1/models")
        assert resp.status_code == 200
        data = resp.json()
        assert data["object"] == "list"
        assert data["data"][0]["id"] == "cactus"


def test_chat_completion_no_tools_returns_text():
    app = openai_shim.build_app(_FakeRouter(([], "Hello there.")))
    with TestClient(app) as c:
        resp = c.post(
            "/v1/chat/completions",
            json={
                "model": "cactus",
                "messages": [{"role": "user", "content": "hi"}],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["object"] == "chat.completion"
        assert body["choices"][0]["message"]["content"] == "Hello there."
        assert body["choices"][0]["finish_reason"] == "stop"


def test_chat_completion_with_tools_emits_tool_calls():
    fake = _FakeRouter(
        ([{"name": "set_timer", "arguments": {"minutes": 5}}], "")
    )
    app = openai_shim.build_app(fake)
    with TestClient(app) as c:
        resp = c.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "set a 5 minute timer"}],
                "tools": [{"type": "function", "function": {"name": "set_timer"}}],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        msg = body["choices"][0]["message"]
        assert body["choices"][0]["finish_reason"] == "tool_calls"
        assert msg["tool_calls"][0]["function"]["name"] == "set_timer"
        args = json.loads(msg["tool_calls"][0]["function"]["arguments"])
        assert args == {"minutes": 5}


def test_list_content_parts_flatten():
    captured: dict = {}

    class Capturing:
        def complete(self, transcript=None, tools=None, messages=None, options=None):
            captured["messages"] = messages
            return ([], "ok")

        def destroy(self):
            pass

    app = openai_shim.build_app(Capturing())
    with TestClient(app) as c:
        c.post(
            "/v1/chat/completions",
            json={
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "hello"},
                            {"type": "text", "text": "world"},
                        ],
                    }
                ]
            },
        )
    assert captured["messages"][0]["content"] == "hello\nworld"


def test_streaming_rejected():
    app = openai_shim.build_app(_FakeRouter(([], "")))
    with TestClient(app) as c:
        resp = c.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "hi"}], "stream": True},
        )
        assert resp.status_code == 400
