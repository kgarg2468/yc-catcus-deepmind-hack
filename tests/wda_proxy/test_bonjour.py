import socket
import time
import pytest
from zeroconf import ServiceBrowser, Zeroconf

from bridge.wda_proxy.bonjour import BonjourAdvertiser


class _Collector:
    def __init__(self): self.found: list[str] = []
    def add_service(self, zc, type_, name): self.found.append(name)
    def remove_service(self, *a, **kw): ...
    def update_service(self, *a, **kw): ...


@pytest.mark.timeout(10)
def test_advertiser_registers():
    ip = socket.gethostbyname(socket.gethostname())
    ad = BonjourAdvertiser(service_name="test-wda", port=8788, ip=ip)
    ad.start()
    try:
        zc = Zeroconf()
        col = _Collector()
        ServiceBrowser(zc, "_mobile-use._tcp.local.", col)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if any("test-wda" in n for n in col.found):
                break
            time.sleep(0.1)
        zc.close()
        assert any("test-wda" in n for n in col.found), f"found={col.found}"
    finally:
        ad.stop()
