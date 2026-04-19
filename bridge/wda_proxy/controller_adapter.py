"""Typed wrapper around iOSDeviceController.

Every controller call exits as either a structured success or an AdapterError.
The FastAPI layer maps AdapterError → HTTPException.
"""

from dataclasses import dataclass
from typing import Literal

from minitap.mobile_use.controllers.ios_controller import iOSDeviceController
from minitap.mobile_use.controllers.types import (
    CoordinatesSelectorRequest, TapOutput,
)

from .models import ScreenshotResp, StateResp, UITreeResp


ErrKind = Literal["device_error", "not_found", "invalid_state"]


@dataclass
class AdapterError(Exception):
    kind: ErrKind
    detail: str

    def __str__(self) -> str:
        return f"[{self.kind}] {self.detail}"


class ControllerAdapter:
    def __init__(self, controller: iOSDeviceController, sim_udid: str, scale: float = 3.0):
        self._c = controller
        self._sim_udid = sim_udid
        self._scale = scale

    @property
    def sim_udid(self) -> str:
        return self._sim_udid

    async def screenshot(self) -> ScreenshotResp:
        png_b64 = await self._c.screenshot()
        return ScreenshotResp(
            png_b64=png_b64,
            width=self._c.device_width,
            height=self._c.device_height,
            scale=self._scale,
        )

    async def ui_tree(self) -> UITreeResp:
        tree = await self._c.get_ui_hierarchy()
        return UITreeResp(accessibility_json=tree)

    async def state(self) -> StateResp:
        info = await self._c.app_current()
        return StateResp(
            bundle_id=getattr(info, "bundle_id", None) if info else None,
            device_info={
                "width": self._c.device_width,
                "height": self._c.device_height,
            },
            sim_id=self._sim_udid,
        )

    async def tap(self, x: float, y: float) -> None:
        res: TapOutput = await self._c.tap(
            coords=CoordinatesSelectorRequest(x=int(x), y=int(y))
        )
        if res.error:
            raise AdapterError(kind="device_error", detail=res.error)

    async def tap_by_id(self, accessibility_id: str) -> None:
        hierarchy = await self._c.get_ui_hierarchy()
        elem, bounds, err = self._c.find_element(
            ui_hierarchy=hierarchy, resource_id=accessibility_id
        )
        if err or not bounds:
            raise AdapterError(
                kind="not_found",
                detail=err or f"no bounds for id='{accessibility_id}'",
            )
        center = bounds.get_center()
        res: TapOutput = await self._c.tap(coords=center)
        if res.error:
            raise AdapterError(kind="device_error", detail=res.error)

    async def swipe(
        self, x1: float, y1: float, x2: float, y2: float, duration_ms: int
    ) -> None:
        err = await self._c.swipe(
            start=CoordinatesSelectorRequest(x=int(x1), y=int(y1)),
            end=CoordinatesSelectorRequest(x=int(x2), y=int(y2)),
            duration=duration_ms,
        )
        if err is not None:
            raise AdapterError(kind="device_error", detail=err)

    async def type(self, text: str) -> None:
        if not await self._c.input_text(text=text):
            raise AdapterError(kind="device_error", detail="input_text returned False")

    async def key(self, which: Literal["home", "back", "enter"]) -> None:
        mapping = {
            "home": self._c.press_home,
            "back": self._c.press_back,
            "enter": self._c.press_enter,
        }
        if not await mapping[which]():
            raise AdapterError(kind="device_error", detail=f"press_{which} returned False")

    async def launch(self, bundle_id: str) -> None:
        if not await self._c.launch_app(package_or_bundle_id=bundle_id):
            raise AdapterError(kind="device_error", detail=f"launch_app({bundle_id}) returned False")
