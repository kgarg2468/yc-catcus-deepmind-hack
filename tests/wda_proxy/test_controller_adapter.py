from unittest.mock import AsyncMock, MagicMock
import pytest

from minitap.mobile_use.controllers.types import (
    TapOutput, Bounds, CoordinatesSelectorRequest,
)

from bridge.wda_proxy.controller_adapter import ControllerAdapter, AdapterError


@pytest.fixture
def fake_controller():
    c = AsyncMock()
    c.device_width = 402
    c.device_height = 874
    c.screenshot = AsyncMock(return_value="AAAA")  # base64 string
    c.get_ui_hierarchy = AsyncMock(
        return_value=[{"type": "Button", "label": "OK",
                       "bounds": "[100,200][200,300]"}]
    )
    c.app_current = AsyncMock(return_value=MagicMock(bundle_id="com.apple.calculator"))
    c.tap = AsyncMock(return_value=TapOutput(error=None))
    c.swipe = AsyncMock(return_value=None)  # None = success
    c.input_text = AsyncMock(return_value=True)
    c.press_home = AsyncMock(return_value=True)
    c.press_back = AsyncMock(return_value=True)
    c.press_enter = AsyncMock(return_value=True)
    c.launch_app = AsyncMock(return_value=True)
    # find_element is synchronous
    c.find_element = MagicMock(return_value=(
        {"type": "Button"},
        Bounds(x1=100, y1=200, x2=200, y2=300),
        None,
    ))
    return c


async def test_screenshot_wraps_base64(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    shot = await a.screenshot()
    assert shot.png_b64 == "AAAA"
    assert shot.width == 402
    assert shot.height == 874


async def test_ui_tree_passthrough(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    tree = await a.ui_tree()
    assert tree.accessibility_json[0]["type"] == "Button"


async def test_state_bundle(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    state = await a.state()
    assert state.bundle_id == "com.apple.calculator"
    assert state.sim_id == "ABC"


async def test_tap_success(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    await a.tap(x=10, y=20)
    called = fake_controller.tap.await_args
    assert called.kwargs["coords"] == CoordinatesSelectorRequest(x=10, y=20)


async def test_tap_failure_raises(fake_controller):
    fake_controller.tap = AsyncMock(return_value=TapOutput(error="IDB tap failed"))
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    with pytest.raises(AdapterError) as e:
        await a.tap(x=10, y=20)
    assert "IDB tap failed" in str(e.value)


async def test_swipe_error_str_raises(fake_controller):
    fake_controller.swipe = AsyncMock(return_value="IDB swipe failed: foo")
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    with pytest.raises(AdapterError):
        await a.swipe(x1=0, y1=0, x2=100, y2=100, duration_ms=300)


async def test_input_text_false_raises(fake_controller):
    fake_controller.input_text = AsyncMock(return_value=False)
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    with pytest.raises(AdapterError):
        await a.type("hello")


async def test_launch_maps_kwarg(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    await a.launch("com.apple.calculator")
    called = fake_controller.launch_app.await_args
    assert called.kwargs["package_or_bundle_id"] == "com.apple.calculator"


async def test_press_key_dispatch(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    await a.key("home")
    fake_controller.press_home.assert_awaited_once()
    await a.key("back")
    fake_controller.press_back.assert_awaited_once()
    await a.key("enter")
    fake_controller.press_enter.assert_awaited_once()


async def test_tap_by_id_uses_find_element_then_center_tap(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    await a.tap_by_id("Button")
    called = fake_controller.find_element.call_args
    assert called.kwargs["resource_id"] == "Button"
    tap_call = fake_controller.tap.await_args
    assert tap_call.kwargs["coords"] == CoordinatesSelectorRequest(x=150, y=250)


async def test_tap_by_id_missing_raises_notfound(fake_controller):
    fake_controller.find_element = MagicMock(return_value=(None, None, "not found"))
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    with pytest.raises(AdapterError) as e:
        await a.tap_by_id("Nope")
    assert e.value.kind == "not_found"
