import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

from bridge.wda_proxy.auth import require_bearer


def _app(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("PROXY_TOKEN", "secret-xyz")
    app = FastAPI()

    @app.get("/ping", dependencies=[Depends(require_bearer)])
    def ping():
        return {"ok": True}

    return TestClient(app)


def test_missing_header_rejected(monkeypatch):
    c = _app(monkeypatch)
    assert c.get("/ping").status_code == 401


def test_wrong_token_rejected(monkeypatch):
    c = _app(monkeypatch)
    r = c.get("/ping", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


def test_correct_token_accepted(monkeypatch):
    c = _app(monkeypatch)
    r = c.get("/ping", headers={"Authorization": "Bearer secret-xyz"})
    assert r.status_code == 200


def test_missing_env_token_is_500(monkeypatch):
    monkeypatch.delenv("PROXY_TOKEN", raising=False)
    app = FastAPI()

    @app.get("/ping", dependencies=[Depends(require_bearer)])
    def ping():
        return {"ok": True}

    c = TestClient(app)
    r = c.get("/ping", headers={"Authorization": "Bearer anything"})
    assert r.status_code == 500  # misconfig, not auth error
