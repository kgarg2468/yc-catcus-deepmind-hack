# wda_proxy

Thin FastAPI service that exposes `minitap.mobile_use.controllers.ios_controller.iOSDeviceController` as a REST API over LAN, advertised via Bonjour. Driven by the iPhone-side Cactus agent from the companion iOS app.

## Run

```bash
export PROXY_TOKEN=$(openssl rand -hex 32)
export SIM_UDID=$(xcrun simctl list devices booted | awk -F'[()]' '/iPhone 17 Pro/ {print $2; exit}')
uv run python -m bridge.wda_proxy
```

Listens on `:8788`. Bonjour name defaults to `wda-<host>` under `_mobile-use._tcp.local.`.

## Routes

- `GET  /healthz` (no auth)
- `POST /screenshot`
- `GET  /ui_tree`
- `GET  /state`
- `POST /action/tap` `{x, y}`
- `POST /action/tap_by_id` `{accessibility_id}` — resolves via `iOSDeviceController.find_element(resource_id=...)`; on iOS this matches the element `type` field, not a true accessibility ID
- `POST /action/swipe` `{x1, y1, x2, y2, duration_ms}`
- `POST /action/type` `{text}`
- `POST /action/key` `{which: home|back|enter}` — volume keys unsupported (no iOS controller primitive)
- `POST /action/launch` `{bundle_id}` — mapped onto `launch_app(package_or_bundle_id=...)` underneath
- `POST /action/wait` `{ms}`

All routes except `/healthz` require `Authorization: Bearer $PROXY_TOKEN`. Every request is correlated by `X-Trace-Id` (echoed back in the response header).

## Tests

Unit (mocked adapter):

```bash
uv run pytest tests/wda_proxy -v -m "not simulator"
```

Integration (booted iPhone 17 Pro simulator):

```bash
export SIM_UDID=$(xcrun simctl list devices booted | awk -F'[()]' '/iPhone 17 Pro/ {print $2; exit}')
uv run pytest -m simulator tests/wda_proxy -v
```
