import logging
from typing import Any

import httpx

log = logging.getLogger("pi-forwarder")


class MacForwarder:
    def __init__(self, url: str, bearer: str = "", timeout_s: float = 30.0) -> None:
        self._url = url.rstrip("/")
        self._bearer = bearer
        self._timeout = timeout_s

    @property
    def enabled(self) -> bool:
        return bool(self._url)

    async def execute(self, *, goal: str | None = None, function_call: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.enabled:
            raise RuntimeError("forwarder disabled (no mac_receiver_url)")
        headers = {"Content-Type": "application/json"}
        if self._bearer:
            headers["Authorization"] = f"Bearer {self._bearer}"
        body: dict[str, Any] = {}
        if goal is not None:
            body["goal"] = goal
        if function_call is not None:
            body["function_call"] = function_call
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            r = await client.post(f"{self._url}/v1/execute", json=body, headers=headers)
            r.raise_for_status()
            return r.json()
