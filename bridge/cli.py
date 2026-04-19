"""wooly CLI: text → Cactus → mobile-use SDK.

  $ wooly "open Safari and search for pizza"
  $ wooly                                       # REPL

Boots one Cactus model handle, serves it as an OpenAI-compat shim on localhost,
points mobile-use at it, then runs each goal string as a mobile-use task.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys

import structlog
import uvicorn

from bridge import agent_thoughts, config, openai_shim
from bridge.cactus_router import CactusRouter
from bridge.mobile_use_adapter import MobileUseAdapter


def _configure_logging(level: str) -> None:
    logging.basicConfig(level=level.upper(), format="%(message)s")
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(),
        ]
    )
    agent_thoughts.install()


async def _start_shim(router: CactusRouter, host: str, port: int) -> asyncio.Task:
    app = openai_shim.build_app(router)
    cfg = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(cfg)
    task = asyncio.create_task(server.serve(), name="openai-shim")
    # Wait until the shim is ready to accept requests
    for _ in range(50):
        await asyncio.sleep(0.1)
        if server.started:
            return task
    raise RuntimeError("openai shim failed to start")


async def _handle(goal: str, adapter: MobileUseAdapter, log: structlog.BoundLogger) -> None:
    log.info("task.start", goal=goal)
    agent_thoughts.set_intent(goal[:40])
    try:
        await adapter.run_task(goal=goal)
        log.info("task.done", goal=goal)
    except Exception as e:
        log.error("task.failed", goal=goal, error=repr(e))
    finally:
        agent_thoughts.clear_intent()


async def _run(args: argparse.Namespace) -> int:
    settings = config.load()
    _configure_logging(settings.log_level)
    log = structlog.get_logger("wooly")

    log.info("boot.cactus", model=settings.cactus_model)
    router = await asyncio.to_thread(
        CactusRouter, settings.cactus_python_dir, settings.cactus_model
    )

    log.info("boot.shim", host=settings.shim_host, port=settings.shim_port)
    shim_task = await _start_shim(router, settings.shim_host, settings.shim_port)
    os.environ["OPENAI_BASE_URL"] = f"http://{settings.shim_host}:{settings.shim_port}/v1"
    os.environ.setdefault("OPENAI_API_KEY", "cactus")

    log.info(
        "boot.mobile_use",
        target=settings.mobile_use_target,
        sim=settings.mobile_use_simulator_name,
    )
    adapter = MobileUseAdapter(
        target=settings.mobile_use_target,
        simulator_name=settings.mobile_use_simulator_name,
        android_serial=settings.mobile_use_android_serial,
    )
    await adapter.init()
    log.info("boot.ready")

    rc = 0
    try:
        if args.command:
            goal = " ".join(args.command).strip()
            await _handle(goal, adapter, log)
        else:
            print("wooly ready — type a goal, Ctrl+D to quit.", file=sys.stderr)
            while True:
                try:
                    line = await asyncio.to_thread(input, "> ")
                except (EOFError, KeyboardInterrupt):
                    print()
                    break
                if line.strip():
                    await _handle(line.strip(), adapter, log)
    finally:
        shim_task.cancel()
        try:
            await shim_task
        except (asyncio.CancelledError, Exception):
            pass
        router.destroy()
    return rc


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="wooly",
        description="Text → on-device Cactus → mobile-use phone automation.",
    )
    parser.add_argument("command", nargs="*", help="Goal string (omit for REPL mode)")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
