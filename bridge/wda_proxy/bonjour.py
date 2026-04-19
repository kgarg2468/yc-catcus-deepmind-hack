"""Bonjour/mDNS advertiser for the WDA proxy."""

import socket
from dataclasses import dataclass, field

from zeroconf import ServiceInfo, Zeroconf

SERVICE_TYPE = "_mobile-use._tcp.local."


@dataclass
class BonjourAdvertiser:
    service_name: str
    port: int
    ip: str
    _zc: Zeroconf | None = field(default=None, init=False, repr=False)
    _info: ServiceInfo | None = field(default=None, init=False, repr=False)

    def start(self) -> None:
        self._zc = Zeroconf()
        fq = f"{self.service_name}.{SERVICE_TYPE}"
        self._info = ServiceInfo(
            SERVICE_TYPE,
            fq,
            addresses=[socket.inet_aton(self.ip)],
            port=self.port,
            properties={"version": "0.1.0"},
            server=f"{self.service_name}.local.",
        )
        self._zc.register_service(self._info)

    def stop(self) -> None:
        if self._zc and self._info:
            self._zc.unregister_service(self._info)
        if self._zc:
            self._zc.close()
        self._zc = None
        self._info = None
