import base64
from unittest.mock import AsyncMock
import pytest
from fastapi.testclient import TestClient

from bridge.wda_proxy.app import create_app
from bridge.wda_proxy.controller_adapter import AdapterError
from bridge.wda_proxy.models import ScreenshotResp, UITreeResp, StateResp


@pytest.fixture
def mock_adapter():
    a = AsyncMock()
    a.sim_udid = "ABC-123"
    a.screenshot = AsyncMock(
        return_value=ScreenshotResp(
            png_b64=base64.b64encode(b"\x89PNG\r\n").decode(),
            width=402, height=874, scale=3.0,
        )
    )
    a.ui_tree = AsyncMock(
        return_value=UITreeResp(accessibility_json=[{"type": "Button"}])
    )
    a.state = AsyncMock(
        return_value=StateResp(
            bundle_id="com.apple.springboard",
            device_info={"width": 402, "height": 874},
            sim_id="ABC-123",
        )
    )
    a.tap = AsyncMock(return_value=None)
    a.tap_by_id = AsyncMock(return_value=None)
    a.swipe = AsyncMock(return_value=None)
    a.type = AsyncMock(return_value=None)
    a.key = AsyncMock(return_value=None)
    a.launch = AsyncMock(return_value=None)
    return a


@pytest.fixture
def client(monkeypatch, mock_adapter):
    monkeypatch.setenv("PROXY_TOKEN", "tok")
    app = create_app(adapter=mock_adapter)
    c = TestClient(app)
    c.headers.update({"Authorization": "Bearer tok"})
    return c


def test_healthz_does_not_require_auth(monkeypatch, mock_adapter):
    monkeypatch.setenv("PROXY_TOKEN", "tok")
    c = TestClient(create_app(adapter=mock_adapter))
    r = c.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "sim_udid": "ABC-123"}


def test_screenshot_route(client, mock_adapter):
    r = client.post("/screenshot")
    assert r.status_code == 200
    body = r.json()
    assert body["width"] == 402 and body["height"] == 874
    mock_adapter.screenshot.assert_awaited_once()


def test_tap_route(client, mock_adapter):
    r = client.post("/action/tap", json={"x": 10, "y": 20})
    assert r.status_code == 200 and r.json()["ok"] is True
    mock_adapter.tap.assert_awaited_once_with(x=10.0, y=20.0)


def test_tap_rejects_negative(client):
    assert client.post("/action/tap", json={"x": -1, "y": 0}).status_code == 422


def test_tap_by_id_route(client, mock_adapter):
    r = client.post("/action/tap_by_id", json={"accessibility_id": "Button"})
    assert r.status_code == 200
    mock_adapter.tap_by_id.assert_awaited_once_with(accessibility_id="Button")


def test_swipe_route(client, mock_adapter):
    r = client.post("/action/swipe", json={
        "x1": 0, "y1": 0, "x2": 100, "y2": 100, "duration_ms": 300,
    })
    assert r.status_code == 200
    mock_adapter.swipe.assert_awaited_once_with(
        x1=0.0, y1=0.0, x2=100.0, y2=100.0, duration_ms=300
    )


def test_type_route(client, mock_adapter):
    r = client.post("/action/type", json={"text": "hi"})
    assert r.status_code == 200
    mock_adapter.type.assert_awaited_once_with(text="hi")


def test_key_route(client, mock_adapter):
    r = client.post("/action/key", json={"which": "home"})
    assert r.status_code == 200
    mock_adapter.key.assert_awaited_once_with(which="home")


def test_launch_route(client, mock_adapter):
    r = client.post("/action/launch", json={"bundle_id": "com.apple.calculator"})
    assert r.status_code == 200
    mock_adapter.launch.assert_awaited_once_with(bundle_id="com.apple.calculator")


def test_wait_blocks_at_least_ms(client):
    import time
    t0 = time.monotonic()
    r = client.post("/action/wait", json={"ms": 150})
    elapsed_ms = (time.monotonic() - t0) * 1000
    assert r.status_code == 200
    assert 140 <= elapsed_ms <= 400


def test_state_route(client):
    r = client.get("/state")
    assert r.status_code == 200
    assert r.json()["bundle_id"] == "com.apple.springboard"


def test_ui_tree_route(client):
    r = client.get("/ui_tree")
    assert r.status_code == 200
    assert r.json()["accessibility_json"][0]["type"] == "Button"


def test_adapter_error_maps_to_502(client, mock_adapter):
    mock_adapter.tap = AsyncMock(
        side_effect=AdapterError(kind="device_error", detail="tap failed")
    )
    r = client.post("/action/tap", json={"x": 1, "y": 1})
    assert r.status_code == 502
    assert "tap failed" in r.json()["detail"]


def test_adapter_not_found_maps_to_404(client, mock_adapter):
    mock_adapter.tap_by_id = AsyncMock(
        side_effect=AdapterError(kind="not_found", detail="missing")
    )
    r = client.post("/action/tap_by_id", json={"accessibility_id": "x"})
    assert r.status_code == 404


def test_auth_required(monkeypatch, mock_adapter):
    monkeypatch.setenv("PROXY_TOKEN", "tok")
    c = TestClient(create_app(adapter=mock_adapter))
    r = c.post("/action/tap", json={"x": 1, "y": 1})
    assert r.status_code == 401
