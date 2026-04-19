"""Pydantic request/response schemas for the WDA proxy.

Note on key schema: `tap_by_id` uses `accessibility_id`. It maps onto the
underlying `iOSDeviceController.find_element(..., resource_id=...)` which
for iOS matches against the element `type` field. `key.which` is limited to
`home|back|enter` because `iOSDeviceController` only implements those three
primitives; volume keys are explicitly out of scope for v1.
"""

from typing import Literal
from pydantic import BaseModel, Field, field_validator

Key = Literal["home", "back", "enter"]


class TapReq(BaseModel):
    x: float = Field(ge=0)
    y: float = Field(ge=0)


class TapByIdReq(BaseModel):
    accessibility_id: str = Field(min_length=1)


class SwipeReq(BaseModel):
    x1: float = Field(ge=0)
    y1: float = Field(ge=0)
    x2: float = Field(ge=0)
    y2: float = Field(ge=0)
    duration_ms: int = Field(default=400, gt=0, le=10_000)


class TypeReq(BaseModel):
    text: str = Field(min_length=1)


class KeyReq(BaseModel):
    which: Key


class LaunchReq(BaseModel):
    bundle_id: str

    @field_validator("bundle_id")
    @classmethod
    def _dotted(cls, v: str) -> str:
        if "." not in v:
            raise ValueError("bundle_id must be a dotted identifier")
        return v


class WaitReq(BaseModel):
    ms: int = Field(gt=0, le=60_000)


class ScreenshotResp(BaseModel):
    png_b64: str
    width: int
    height: int
    scale: float


class UITreeResp(BaseModel):
    accessibility_json: list[dict]


class StateResp(BaseModel):
    bundle_id: str | None
    device_info: dict
    sim_id: str | None


class ActionResp(BaseModel):
    ok: bool
    detail: str | None = None
