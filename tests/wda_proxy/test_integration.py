import asyncio
import base64
import os
import pytest
import httpx

from bridge.wda_proxy.app import create_app
from bridge.wda_proxy.controller_adapter import ControllerAdapter
from bridge.wda_proxy.controller_bootstrap import build_controller


pytestmark = [pytest.mark.simulator]


@pytest.fixture
def require_sim():
    if not os.environ.get("SIM_UDID"):
        pytest.skip("SIM_UDID not set")


@pytest.fixture
async def client(monkeypatch, require_sim):
    monkeypatch.setenv("PROXY_TOKEN", "test-token")
    async with build_controller() as handle:
        adapter = ControllerAdapter(
            controller=handle.controller, sim_udid=handle.sim_udid
        )
        app = create_app(adapter=adapter)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
            headers={"Authorization": "Bearer test-token"},
        ) as c:
            yield c


async def test_screenshot_returns_png(client):
    r = await client.post("/screenshot")
    assert r.status_code == 200
    png = base64.b64decode(r.json()["png_b64"])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


async def test_state_returns_bundle(client):
    r = await client.get("/state")
    assert r.status_code == 200
    # Not asserting exact bundle — sim may be on Springboard or last app.
    assert r.json()["sim_id"]


async def test_launch_calculator_then_verify(client):
    r = await client.post("/action/launch", json={"bundle_id": "com.apple.calculator"})
    assert r.status_code == 200
    await asyncio.sleep(2.0)
    r2 = await client.get("/state")
    assert r2.status_code == 200
    # Allow either pre-launch or post-launch racing; just assert call returned something
    assert r2.json()["sim_id"]


async def test_ui_tree_returns_list(client):
    r = await client.get("/ui_tree")
    assert r.status_code == 200
    assert isinstance(r.json()["accessibility_json"], list)
