"""FastAPI app exposing ControllerAdapter as REST."""

import asyncio
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .auth import require_bearer
from .controller_adapter import AdapterError, ControllerAdapter
from .logging import add_trace_id_middleware
from .models import (
    ActionResp, KeyReq, LaunchReq, ScreenshotResp, StateResp, SwipeReq,
    TapByIdReq, TapReq, TypeReq, UITreeResp, WaitReq,
)


def create_app(adapter: ControllerAdapter) -> FastAPI:
    app = FastAPI(title="wda_proxy", version="0.1.0")
    add_trace_id_middleware(app)

    auth = [Depends(require_bearer)]

    @app.exception_handler(AdapterError)
    async def _handle_adapter_err(_req: Request, exc: AdapterError) -> JSONResponse:
        status = 404 if exc.kind == "not_found" else 502
        return JSONResponse({"detail": exc.detail}, status_code=status)

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {"ok": True, "sim_udid": adapter.sim_udid}

    @app.post("/screenshot", response_model=ScreenshotResp, dependencies=auth)
    async def screenshot() -> ScreenshotResp:
        return await adapter.screenshot()

    @app.get("/ui_tree", response_model=UITreeResp, dependencies=auth)
    async def ui_tree() -> UITreeResp:
        return await adapter.ui_tree()

    @app.get("/state", response_model=StateResp, dependencies=auth)
    async def state() -> StateResp:
        return await adapter.state()

    @app.post("/action/tap", response_model=ActionResp, dependencies=auth)
    async def tap(req: TapReq) -> ActionResp:
        await adapter.tap(x=req.x, y=req.y)
        return ActionResp(ok=True)

    @app.post("/action/tap_by_id", response_model=ActionResp, dependencies=auth)
    async def tap_by_id(req: TapByIdReq) -> ActionResp:
        await adapter.tap_by_id(accessibility_id=req.accessibility_id)
        return ActionResp(ok=True)

    @app.post("/action/swipe", response_model=ActionResp, dependencies=auth)
    async def swipe(req: SwipeReq) -> ActionResp:
        await adapter.swipe(
            x1=req.x1, y1=req.y1, x2=req.x2, y2=req.y2, duration_ms=req.duration_ms
        )
        return ActionResp(ok=True)

    @app.post("/action/type", response_model=ActionResp, dependencies=auth)
    async def type_(req: TypeReq) -> ActionResp:
        await adapter.type(text=req.text)
        return ActionResp(ok=True)

    @app.post("/action/key", response_model=ActionResp, dependencies=auth)
    async def key(req: KeyReq) -> ActionResp:
        await adapter.key(which=req.which)
        return ActionResp(ok=True)

    @app.post("/action/launch", response_model=ActionResp, dependencies=auth)
    async def launch(req: LaunchReq) -> ActionResp:
        await adapter.launch(bundle_id=req.bundle_id)
        return ActionResp(ok=True)

    @app.post("/action/wait", response_model=ActionResp, dependencies=auth)
    async def wait(req: WaitReq) -> ActionResp:
        await asyncio.sleep(req.ms / 1000.0)
        return ActionResp(ok=True)

    return app
