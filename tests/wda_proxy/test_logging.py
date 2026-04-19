import json
import logging
import uuid
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bridge.wda_proxy.logging import (
    JsonFormatter, add_trace_id_middleware, current_trace_id,
)


def test_json_formatter_emits_valid_json():
    rec = logging.LogRecord(
        name="t", level=logging.INFO, pathname="x", lineno=1,
        msg="hello", args=(), exc_info=None,
    )
    rec.trace_id = "abc"
    rec.route = "/tap"
    out = JsonFormatter().format(rec)
    obj = json.loads(out)
    assert obj["msg"] == "hello"
    assert obj["level"] == "INFO"
    assert obj["trace_id"] == "abc"
    assert obj["route"] == "/tap"


def test_middleware_generates_trace_id_when_missing():
    app = FastAPI()
    add_trace_id_middleware(app)

    @app.get("/ping")
    def ping():
        return {"trace_id": current_trace_id()}

    c = TestClient(app)
    r = c.get("/ping")
    assert r.status_code == 200
    uuid.UUID(r.json()["trace_id"])  # raises if not a UUID
    assert r.headers["X-Trace-Id"] == r.json()["trace_id"]


def test_middleware_preserves_client_trace_id():
    app = FastAPI()
    add_trace_id_middleware(app)

    @app.get("/ping")
    def ping():
        return {"trace_id": current_trace_id()}

    c = TestClient(app)
    r = c.get("/ping", headers={"X-Trace-Id": "client-123"})
    assert r.json()["trace_id"] == "client-123"
    assert r.headers["X-Trace-Id"] == "client-123"
