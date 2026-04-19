"""HTTP receiver: accepts intent JSON from Pi, drives iOS Simulator directly.

v1: bypasses mobile-use's planner LLM loop entirely. Parses goal text into
known action verbs (open app, type, screenshot, ...) and executes via xcrun simctl.

  $ uv run wooly-receiver
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
import traceback
from contextlib import asynccontextmanager
from typing import Any

import structlog
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from bridge import cactus_cloud, config
from bridge.sim_controller import SimpleSimController

log = structlog.get_logger("wooly-receiver")

_sim: SimpleSimController | None = None
_settings = config.load()
_boot_t = time.time()
_shared_key = os.environ.get("WOOLY_SHARED_KEY", "")


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _sim

    logging.basicConfig(level=_settings.log_level.upper(), format="%(message)s")
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(),
        ]
    )

    log.info("boot.sim", target=_settings.mobile_use_target, sim=_settings.mobile_use_simulator_name)
    _sim = SimpleSimController(simulator_name=_settings.mobile_use_simulator_name)
    await _sim.init()
    log.info("boot.ready")

    try:
        yield
    finally:
        pass


app = FastAPI(title="wooly intent receiver (sim direct)", lifespan=lifespan)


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
    action: str
    args: dict[str, Any]
    success: bool
    output: str = ""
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
        return f"{name}({', '.join(f'{k}={v!r}' for k, v in args.items())})"
    raise HTTPException(status_code=400, detail="provide goal or function_call")


@app.get("/v1/healthz")
async def healthz() -> dict[str, Any]:
    return {
        "status": "ok" if _sim is not None else "loading",
        "target": _settings.mobile_use_target,
        "sim": _settings.mobile_use_simulator_name,
        "uptime_s": int(time.time() - _boot_t),
    }


@app.post("/v1/execute", response_model=ExecuteResponse, dependencies=[Depends(require_bearer)])
async def execute(req: ExecuteRequest) -> ExecuteResponse:
    if _sim is None:
        raise HTTPException(status_code=503, detail="sim not initialized")

    goal = _resolve_goal(req)
    if not goal:
        raise HTTPException(status_code=400, detail="empty goal")

    log.info("execute.start", goal=goal)
    t0 = time.time()
    try:
        result = await _sim.parse_and_execute(goal)
        # Cloud fallback when sim_controller can't parse / fails
        cloud_key = os.environ.get("OPENROUTER_API_KEY", "") or os.environ.get("CACTUS_CLOUD_API_KEY", "")
        if cloud_key and (result.action == "unknown" or (not result.success and result.action != "open_app")):
            log.info("cloud fallback", goal=goal)
            cloud_result = await _try_cloud(goal, cloud_key)
            if cloud_result is not None:
                result = cloud_result
        duration_ms = int((time.time() - t0) * 1000)
        log.info("execute.done", goal=goal, action=result.action, success=result.success, duration_ms=duration_ms)
        return ExecuteResponse(
            goal=goal,
            action=result.action,
            args=result.args,
            success=result.success,
            output=result.output,
            error=result.error,
            duration_ms=duration_ms,
        )
    except Exception as e:
        duration_ms = int((time.time() - t0) * 1000)
        tb = traceback.format_exc()
        log.error("execute.fail", goal=goal, error=repr(e), duration_ms=duration_ms)
        return ExecuteResponse(
            goal=goal, action="error", args={}, success=False,
            error=f"{repr(e)}\n{tb}", duration_ms=duration_ms,
        )


async def _gather_visible() -> tuple[str, list[str]]:
    """Take screenshot + collect visible interactive elements. Returns (path, list)."""
    assert _sim is not None
    shot = await _sim._screenshot()
    if not shot.success:
        return "", []
    nodes = _sim._flatten_ui(await _sim._ui_tree())
    visible: list[str] = []
    for n in nodes:
        label = (n.get("AXLabel") or "").strip()
        value = (n.get("AXValue") or "").strip()
        typ = n.get("type", "")
        if typ in ("Button", "Cell", "Link", "TextField", "SearchField", "StaticText") and (label or value):
            visible.append(f"{typ}: {label or '(unlabeled)'}{(' = ' + value) if value and value != label else ''}")
    return shot.output, visible


async def _try_cloud(goal: str, api_key: str, max_steps: int = 6):
    """Loop: ask cloud for next verb based on current screen, execute, repeat until 'done' or max_steps."""
    if _sim is None:
        return None
    from bridge.sim_controller import ActionResult

    last_result: ActionResult | None = None
    for step in range(max_steps):
        shot_path, visible = await _gather_visible()
        if not shot_path:
            break
        cloud = await cactus_cloud.cloud_action(
            transcript=goal,
            screenshot_path=shot_path,
            visible_elements=visible,
            api_key=api_key,
        )
        if not cloud.get("ok"):
            log.warning("cloud failed", step=step, **cloud)
            break
        verb = cloud["verb"]
        log.info("cloud verb", step=step, verb=verb)
        if verb.lower() == "done" or not verb:
            return last_result or ActionResult(
                action="done",
                args={"steps": step, "raw": cloud["raw"]},
                success=True,
                output="cloud says done",
            )
        result = await _sim.parse_and_execute(verb)
        result.args["cloud_verb"] = verb
        result.args["cloud_step"] = step
        last_result = result
        if not result.success:
            return result
        # tiny pause for UI to settle
        await asyncio.sleep(0.6)
    return last_result


def main() -> None:
    host = os.environ.get("WOOLY_RECEIVER_HOST", "0.0.0.0")
    port = int(os.environ.get("WOOLY_RECEIVER_PORT", "9200"))
    uvicorn.run("bridge.intent_receiver:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
