"""HTTP receiver: accepts intent JSON from Pi, runs mobile-use on iOS Simulator.

Boots the same stack as bridge.cli (Cactus → openai shim → MobileUseAdapter)
and exposes /v1/execute for the Pi forwarder to call.

  $ uv run wooly-receiver
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Any

import structlog
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from bridge import agent_thoughts, config, openai_shim
from bridge.cactus_router import CactusRouter
from bridge.mobile_use_adapter import MobileUseAdapter

log = structlog.get_logger("wooly-receiver")

_router: CactusRouter | None = None
_adapter: MobileUseAdapter | None = None
_shim_task: asyncio.Task | None = None
_settings = config.load()
_boot_t = time.time()
_shared_key = os.environ.get("WOOLY_SHARED_KEY", "")


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _router, _adapter, _shim_task

    logging.basicConfig(level=_settings.log_level.upper(), format="%(message)s")
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(),
        ]
    )
    agent_thoughts.install()

    log.info("boot.cactus", model=_settings.cactus_model)
    _router = await asyncio.to_thread(
        CactusRouter, _settings.cactus_python_dir, _settings.cactus_model
    )

    log.info("boot.shim", host=_settings.shim_host, port=_settings.shim_port)
    app_shim = openai_shim.build_app(_router)
    cfg = uvicorn.Config(app_shim, host=_settings.shim_host, port=_settings.shim_port, log_level="warning")
    server = uvicorn.Server(cfg)
    _shim_task = asyncio.create_task(server.serve(), name="openai-shim")
    for _ in range(50):
        await asyncio.sleep(0.1)
        if server.started:
            break

    os.environ["OPENAI_BASE_URL"] = f"http://{_settings.shim_host}:{_settings.shim_port}/v1"
    os.environ.setdefault("OPENAI_API_KEY", "cactus")

    log.info("boot.mobile_use", target=_settings.mobile_use_target, sim=_settings.mobile_use_simulator_name)
    _adapter = MobileUseAdapter(
        target=_settings.mobile_use_target,
        simulator_name=_settings.mobile_use_simulator_name,
        android_serial=_settings.mobile_use_android_serial,
    )
    await _adapter.init()
    log.info("boot.ready")

    try:
        yield
    finally:
        if _shim_task is not None:
            _shim_task.cancel()
            try:
                await _shim_task
            except (asyncio.CancelledError, Exception):
                pass
        if _router is not None:
            _router.destroy()


app = FastAPI(title="wooly intent receiver", lifespan=lifespan)


def require_bearer(request: Request) -> None:
    if not _shared_key:
        return
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer ") or auth[len("Bearer "):] != _shared_key:
        raise HTTPException(status_code=401, detail="invalid bearer")


class ExecuteRequest(BaseModel):
    goal: str | None = None
    function_call: dict[str, Any] | None = Field(default=None, description="{'name': str, 'arguments': dict}")


class ExecuteResponse(BaseModel):
    goal: str
    success: bool
    error: str | None = None
    duration_ms: int


def _resolve_goal(req: ExecuteRequest) -> str:
    if req.goal:
        return req.goal.strip()
    if req.function_call:
        name = req.function_call.get("name", "")
        args = req.function_call.get("arguments") or {}
        if name == "run_mobile_use_goal" and "goal" in args:
            return str(args["goal"]).strip()
        # generic fallback: stringify
        return f"{name}({', '.join(f'{k}={v!r}' for k, v in args.items())})"
    raise HTTPException(status_code=400, detail="provide goal or function_call")


@app.get("/v1/healthz")
async def healthz() -> dict[str, Any]:
    return {
        "status": "ok" if _adapter is not None else "loading",
        "model": _settings.cactus_model,
        "target": _settings.mobile_use_target,
        "sim": _settings.mobile_use_simulator_name,
        "uptime_s": int(time.time() - _boot_t),
    }


@app.post("/v1/execute", response_model=ExecuteResponse, dependencies=[Depends(require_bearer)])
async def execute(req: ExecuteRequest) -> ExecuteResponse:
    if _adapter is None:
        raise HTTPException(status_code=503, detail="adapter not initialized")

    goal = _resolve_goal(req)
    if not goal:
        raise HTTPException(status_code=400, detail="empty goal")

    log.info("execute.start", goal=goal)
    agent_thoughts.set_intent(goal[:40])
    t0 = time.time()
    try:
        await _adapter.run_task(goal=goal)
        duration_ms = int((time.time() - t0) * 1000)
        log.info("execute.ok", goal=goal, duration_ms=duration_ms)
        return ExecuteResponse(goal=goal, success=True, error=None, duration_ms=duration_ms)
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        duration_ms = int((time.time() - t0) * 1000)
        log.error("execute.fail", goal=goal, error=repr(e), duration_ms=duration_ms, tb=tb)
        return ExecuteResponse(goal=goal, success=False, error=f"{repr(e)}\n{tb}", duration_ms=duration_ms)
    finally:
        agent_thoughts.clear_intent()


def main() -> None:
    host = os.environ.get("WOOLY_RECEIVER_HOST", "0.0.0.0")
    port = int(os.environ.get("WOOLY_RECEIVER_PORT", "9200"))
    uvicorn.run("bridge.intent_receiver:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
