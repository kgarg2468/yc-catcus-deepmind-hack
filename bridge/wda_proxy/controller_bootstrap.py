"""Construct and own an iOSDeviceController tied to a booted simulator.

Env:
  SIM_UDID     — booted iPhone 17 Pro simulator UDID (required)
  SIM_WIDTH    — device logical width in points (default 402 for iPhone 17 Pro)
  SIM_HEIGHT   — device logical height in points (default 874)

`IdbClientWrapper` requires an explicit `init_companion()` call to spawn and
wire up the idb_companion process. We manage that lifecycle here; `cleanup()`
must be awaited on shutdown.
"""

import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncIterator

from minitap.mobile_use.clients.idb_client import IdbClientWrapper
from minitap.mobile_use.controllers.ios_controller import iOSDeviceController


@dataclass(frozen=True)
class ControllerHandle:
    controller: iOSDeviceController
    sim_udid: str
    idb: IdbClientWrapper


@asynccontextmanager
async def build_controller() -> AsyncIterator[ControllerHandle]:
    sim_udid = os.environ.get("SIM_UDID")
    if not sim_udid:
        raise RuntimeError("SIM_UDID env var is required")
    width = int(os.environ.get("SIM_WIDTH", "402"))
    height = int(os.environ.get("SIM_HEIGHT", "874"))

    idb = IdbClientWrapper(udid=sim_udid)
    ok = await idb.init_companion()
    if not ok:
        raise RuntimeError(f"idb_companion failed to start for {sim_udid}")

    controller = iOSDeviceController(
        ios_client=idb,
        device_id=sim_udid,
        device_width=width,
        device_height=height,
    )
    try:
        yield ControllerHandle(controller=controller, sim_udid=sim_udid, idb=idb)
    finally:
        await idb.cleanup()
