"""Uvicorn entrypoint: python -m bridge.wda_proxy"""

import asyncio
import os
import socket
import sys

import uvicorn

from .app import create_app
from .bonjour import BonjourAdvertiser
from .controller_adapter import ControllerAdapter
from .controller_bootstrap import build_controller
from .logging import configure_root_logging


def _local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


async def _amain() -> None:
    configure_root_logging()

    port = int(os.environ.get("PROXY_PORT", "8788"))
    service_name = os.environ.get(
        "PROXY_SERVICE_NAME",
        f"wda-{socket.gethostname().split('.')[0]}",
    )

    async with build_controller() as handle:
        adapter = ControllerAdapter(
            controller=handle.controller,
            sim_udid=handle.sim_udid,
        )
        app = create_app(adapter=adapter)
        ad = BonjourAdvertiser(service_name=service_name, port=port, ip=_local_ip())
        await asyncio.to_thread(ad.start)
        try:
            config = uvicorn.Config(
                app, host="0.0.0.0", port=port, log_config=None
            )
            await uvicorn.Server(config).serve()
        finally:
            await asyncio.to_thread(ad.stop)


def main() -> None:
    try:
        asyncio.run(_amain())
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
