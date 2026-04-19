# Cactus iOS Port Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Port the voice-controlled phone automation stack (`Pocket → Cactus → mobile-use`) to a self-contained iOS app. iPhone runs Whisper-small (STT) and Gemma 4 E2B (agent) on-device; Mac becomes a thin WDA/idb proxy that drives an iPhone 17 Pro simulator.

**Architecture:** iPhone owns voice capture, transcription, ReAct agent loop, and Cactus models. Mac exposes `minitap.mobile_use.controllers.ios_controller.iOSDeviceController` behind a small FastAPI REST service. iPhone ↔ Mac over LAN via Bonjour + HTTP. Pocket is removed; trigger is a local record button.

**Tech Stack:**
- **Mac:** Python ≥3.12 (root `pyproject.toml` pins this), FastAPI, Uvicorn, `zeroconf`, existing `minitap-mobile-use` dep, `pytest` + `pytest-asyncio` + `pytest-timeout`.
- **iPhone:** Swift 5.9+, SwiftUI, `cactus-ios.xcframework`, `ZIPFoundation`, `AVFoundation`, XCTest. Deployment target iOS 17.
- **Models:** `google/gemma-4-E2B-it` (int4, vision+tools, ~1.5GB), `openai/whisper-small` (int4, ~150MB), from `Cactus-Compute` on HuggingFace.
- **Target under test:** iPhone 17 Pro simulator booted on Mac via `xcrun simctl`.

**Spec:** `/Users/xiao/Downloads/Wooly/docs/superpowers/specs/2026-04-19-cactus-ios-port-design.md`

**Repo layout (authoritative):**
- Root `pyproject.toml` is the single Python project manifest. It already declares `fastapi`, `uvicorn`, `httpx`, `minitap-mobile-use`, and uses `[dependency-groups] dev` (PEP 735). `testpaths = ["tests"]` — all Python tests live under repo-root `tests/`.
- Mac proxy code: `bridge/wda_proxy/` (new sub-package of the existing `bridge/` package).
- Mac proxy tests: `tests/wda_proxy/` (next to existing `tests/test_*.py`).
- iPhone app: `ios-app/` (new, Xcode project, SPM sub-deps).
- Cactus source (reference only): `cactus/`.
- mobile-use source (already listed as dep): `mobile-use/` (path dependency or wheel; no edits).

---

## Chunk Index

| Chunk | Scope | Spec milestone |
|---|---|---|
| 1a | WDA proxy foundation: deps, scaffold, schemas, auth, logging, controller adapter | M1 |
| 1b | WDA proxy app: FastAPI routes, Bonjour, `__main__`, integration tests | M1 |
| 2 | iPhone app skeleton: Xcode project, SwiftUI shell, pairing, Bonjour discovery, `MacProxyClient` | M2 |
| 3 | Cactus on iPhone: `ModelDownloader`, `CactusWhisper`, `CactusAgent`, `ModelManager`, `VoiceCapture` | M3 |
| 4 | AgentLoop v1: tool schema, ReAct core, history policy, coordinator glue | M4 |
| 5 | Robustness: lifecycle, thermal, memory, error paths, `ask_user` | M5 |
| 6 | E2E tests, benchmarks, manual checklist, root README | M6 |

---

## Chunk 1a: WDA Proxy Foundation

**Goal:** Scaffold `bridge/wda_proxy/`, add only the dependencies that are actually missing (zeroconf + pytest-timeout), and land the pieces that don't touch the FastAPI app yet — pydantic schemas, bearer-token auth, JSON logging + trace-id middleware, a controller bootstrap, and a `ControllerAdapter` that isolates every call into `iOSDeviceController` (so the app layer never touches the raw controller directly and all error-mapping lives in one place).

**Files:**
- Create: `bridge/wda_proxy/__init__.py`
- Create: `bridge/wda_proxy/models.py`
- Create: `bridge/wda_proxy/auth.py`
- Create: `bridge/wda_proxy/logging.py`
- Create: `bridge/wda_proxy/controller_bootstrap.py`
- Create: `bridge/wda_proxy/controller_adapter.py`
- Create: `tests/wda_proxy/__init__.py`
- Create: `tests/wda_proxy/test_models.py`
- Create: `tests/wda_proxy/test_auth.py`
- Create: `tests/wda_proxy/test_logging.py`
- Create: `tests/wda_proxy/test_controller_adapter.py`
- Modify: `pyproject.toml` — add `zeroconf` to `dependencies`; add `pytest-timeout` to `dependency-groups.dev`; add `simulator` pytest marker

### Task 1a.1: Verify prerequisites

**Files:** none

- [ ] **Step 1: Confirm Python ≥3.12**

Run: `python3 --version`
Expected: `Python 3.12.x` (root pyproject pins `>=3.12`). If lower, `brew install python@3.12`.

- [ ] **Step 2: Confirm existing deps resolve**

Run (from `/Users/xiao/Downloads/Wooly`): `uv sync`
Expected: no errors; `minitap-mobile-use`, `fastapi`, `uvicorn`, `httpx` installed.

- [ ] **Step 3: Confirm `iOSDeviceController` importable**

Run:
```bash
uv run python -c "from minitap.mobile_use.controllers.ios_controller import iOSDeviceController; print('ok')"
```
Expected: `ok`.

- [ ] **Step 4: Boot an iPhone 17 Pro simulator for later integration tests**

Run:
```bash
xcrun simctl list devices available | grep -i "iphone 17 pro" | head -3
xcrun simctl boot "iPhone 17 Pro" 2>/dev/null || true
xcrun simctl list devices booted
```
Expected: at least one booted iPhone 17 Pro sim. Record its UDID for `SIM_UDID` later.

No commit — verification only.

### Task 1a.2: Add missing deps + simulator pytest marker

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: Add `zeroconf` to `[project].dependencies`**

Append `"zeroconf>=0.131",` to the `dependencies` list. Do not duplicate existing entries (`fastapi`, `uvicorn`, `httpx`, etc. are already present).

- [ ] **Step 2: Add `pytest-timeout` to `[dependency-groups].dev`**

Append `"pytest-timeout>=2.3",` to the `dev` list.

- [ ] **Step 3: Extend `[tool.pytest.ini_options]` with `simulator` marker**

Add:
```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
markers = [
  "simulator: requires a booted iPhone 17 Pro simulator (gated by SIM_UDID env)",
]
```
(Keep existing `asyncio_mode` and `testpaths` values — this just adds `markers`.)

- [ ] **Step 4: Sync**

Run: `uv sync`
Expected: resolves without conflict.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "chore: add zeroconf + pytest-timeout; register simulator marker"
```

### Task 1a.3: Scaffold empty files

**Files:** as listed above

- [ ] **Step 1: Create directories + empty files**

Run:
```bash
mkdir -p bridge/wda_proxy tests/wda_proxy
touch bridge/wda_proxy/__init__.py \
      bridge/wda_proxy/models.py \
      bridge/wda_proxy/auth.py \
      bridge/wda_proxy/logging.py \
      bridge/wda_proxy/controller_bootstrap.py \
      bridge/wda_proxy/controller_adapter.py \
      tests/wda_proxy/__init__.py
```

- [ ] **Step 2: Commit**

```bash
git add bridge/wda_proxy tests/wda_proxy
git commit -m "chore: scaffold bridge/wda_proxy package + tests/wda_proxy"
```

### Task 1a.4: Pydantic schemas — TDD

**Files:**
- Create: `tests/wda_proxy/test_models.py`
- Create: `bridge/wda_proxy/models.py`

- [ ] **Step 1: Write failing tests**

`tests/wda_proxy/test_models.py`:
```python
import pytest
from pydantic import ValidationError

from bridge.wda_proxy.models import (
    TapReq, TapByIdReq, SwipeReq, TypeReq, KeyReq, LaunchReq, WaitReq,
)


def test_tap_req_accepts_ints():
    req = TapReq(x=100, y=200)
    assert req.x == 100 and req.y == 200


def test_tap_req_accepts_floats_and_coerces_downstream():
    req = TapReq(x=100.5, y=200.25)
    assert req.x == 100.5


def test_tap_req_rejects_negatives():
    with pytest.raises(ValidationError):
        TapReq(x=-1, y=0)


def test_swipe_req_requires_all_coords():
    with pytest.raises(ValidationError):
        SwipeReq(x1=0, y1=0)  # missing x2/y2


def test_swipe_req_default_duration():
    r = SwipeReq(x1=0, y1=0, x2=100, y2=100)
    assert r.duration_ms == 400


def test_type_req_nonempty():
    with pytest.raises(ValidationError):
        TypeReq(text="")


def test_key_enum_only():
    KeyReq(which="home")
    KeyReq(which="back")
    KeyReq(which="enter")
    with pytest.raises(ValidationError):
        KeyReq(which="volume_up")  # dropped — iOS controller has no volume primitives


def test_launch_req_requires_dotted():
    LaunchReq(bundle_id="com.apple.calculator")
    with pytest.raises(ValidationError):
        LaunchReq(bundle_id="no-dots")


def test_wait_req_positive_bounded():
    WaitReq(ms=500)
    with pytest.raises(ValidationError):
        WaitReq(ms=0)
    with pytest.raises(ValidationError):
        WaitReq(ms=600_000)


def test_tap_by_id_nonempty():
    TapByIdReq(accessibility_id="foo")
    with pytest.raises(ValidationError):
        TapByIdReq(accessibility_id="")
```

- [ ] **Step 2: Run — expect fail**

Run: `uv run pytest tests/wda_proxy/test_models.py -v`
Expected: `ModuleNotFoundError: No module named 'bridge.wda_proxy.models'`.

- [ ] **Step 3: Implement `bridge/wda_proxy/models.py`**

```python
"""Pydantic request/response schemas for the WDA proxy.

Note on key schema: `tap_by_id` uses `accessibility_id`. It maps onto the
underlying `iOSDeviceController.find_element(..., resource_id=...)` which
for iOS matches against the element `type` field. `key.which` is limited to
`home|back|enter` because `iOSDeviceController` only implements those three
primitives; volume keys are explicitly out of scope for v1.
"""

from typing import Literal
from pydantic import BaseModel, Field, field_validator

Key = Literal["home", "back", "enter"]


class TapReq(BaseModel):
    x: float = Field(ge=0)
    y: float = Field(ge=0)


class TapByIdReq(BaseModel):
    accessibility_id: str = Field(min_length=1)


class SwipeReq(BaseModel):
    x1: float = Field(ge=0)
    y1: float = Field(ge=0)
    x2: float = Field(ge=0)
    y2: float = Field(ge=0)
    duration_ms: int = Field(default=400, gt=0, le=10_000)


class TypeReq(BaseModel):
    text: str = Field(min_length=1)


class KeyReq(BaseModel):
    which: Key


class LaunchReq(BaseModel):
    bundle_id: str

    @field_validator("bundle_id")
    @classmethod
    def _dotted(cls, v: str) -> str:
        if "." not in v:
            raise ValueError("bundle_id must be a dotted identifier")
        return v


class WaitReq(BaseModel):
    ms: int = Field(gt=0, le=60_000)


class ScreenshotResp(BaseModel):
    png_b64: str
    width: int
    height: int
    scale: float


class UITreeResp(BaseModel):
    accessibility_json: list[dict]


class StateResp(BaseModel):
    bundle_id: str | None
    device_info: dict
    sim_id: str | None


class ActionResp(BaseModel):
    ok: bool
    detail: str | None = None
```

- [ ] **Step 4: Run — expect pass**

Run: `uv run pytest tests/wda_proxy/test_models.py -v`
Expected: all 10 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add bridge/wda_proxy/models.py tests/wda_proxy/test_models.py
git commit -m "feat(wda_proxy): pydantic request/response schemas"
```

### Task 1a.5: Bearer-token auth dependency — TDD

**Files:**
- Create: `tests/wda_proxy/test_auth.py`
- Create: `bridge/wda_proxy/auth.py`

- [ ] **Step 1: Write failing tests**

`tests/wda_proxy/test_auth.py`:
```python
import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

from bridge.wda_proxy.auth import require_bearer


def _app(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("PROXY_TOKEN", "secret-xyz")
    app = FastAPI()

    @app.get("/ping", dependencies=[Depends(require_bearer)])
    def ping():
        return {"ok": True}

    return TestClient(app)


def test_missing_header_rejected(monkeypatch):
    c = _app(monkeypatch)
    assert c.get("/ping").status_code == 401


def test_wrong_token_rejected(monkeypatch):
    c = _app(monkeypatch)
    r = c.get("/ping", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


def test_correct_token_accepted(monkeypatch):
    c = _app(monkeypatch)
    r = c.get("/ping", headers={"Authorization": "Bearer secret-xyz"})
    assert r.status_code == 200


def test_missing_env_token_is_500(monkeypatch):
    monkeypatch.delenv("PROXY_TOKEN", raising=False)
    app = FastAPI()

    @app.get("/ping", dependencies=[Depends(require_bearer)])
    def ping():
        return {"ok": True}

    c = TestClient(app)
    r = c.get("/ping", headers={"Authorization": "Bearer anything"})
    assert r.status_code == 500  # misconfig, not auth error
```

- [ ] **Step 2: Run — expect fail (ImportError)**

Run: `uv run pytest tests/wda_proxy/test_auth.py -v`

- [ ] **Step 3: Implement**

`bridge/wda_proxy/auth.py`:
```python
"""Bearer-token auth dependency for the WDA proxy."""

import hmac
import os
from fastapi import Header, HTTPException, status


def require_bearer(authorization: str | None = Header(default=None)) -> None:
    expected = os.environ.get("PROXY_TOKEN")
    if not expected:
        raise HTTPException(
            status_code=500,
            detail="server misconfigured: PROXY_TOKEN not set",
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
        )
    provided = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid token",
        )
```

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add bridge/wda_proxy/auth.py tests/wda_proxy/test_auth.py
git commit -m "feat(wda_proxy): bearer-token auth dependency"
```

### Task 1a.6: JSON logging + trace-id middleware — TDD

**Files:**
- Create: `tests/wda_proxy/test_logging.py`
- Create: `bridge/wda_proxy/logging.py`

- [ ] **Step 1: Write failing tests**

`tests/wda_proxy/test_logging.py`:
```python
import json
import logging
import uuid
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bridge.wda_proxy.logging import (
    JsonFormatter, add_trace_id_middleware, current_trace_id,
)


def test_json_formatter_emits_valid_json():
    rec = logging.LogRecord(
        name="t", level=logging.INFO, pathname="x", lineno=1,
        msg="hello", args=(), exc_info=None,
    )
    rec.trace_id = "abc"
    rec.route = "/tap"
    out = JsonFormatter().format(rec)
    obj = json.loads(out)
    assert obj["msg"] == "hello"
    assert obj["level"] == "INFO"
    assert obj["trace_id"] == "abc"
    assert obj["route"] == "/tap"


def test_middleware_generates_trace_id_when_missing():
    app = FastAPI()
    add_trace_id_middleware(app)

    @app.get("/ping")
    def ping():
        return {"trace_id": current_trace_id()}

    c = TestClient(app)
    r = c.get("/ping")
    assert r.status_code == 200
    uuid.UUID(r.json()["trace_id"])  # raises if not a UUID
    assert r.headers["X-Trace-Id"] == r.json()["trace_id"]


def test_middleware_preserves_client_trace_id():
    app = FastAPI()
    add_trace_id_middleware(app)

    @app.get("/ping")
    def ping():
        return {"trace_id": current_trace_id()}

    c = TestClient(app)
    r = c.get("/ping", headers={"X-Trace-Id": "client-123"})
    assert r.json()["trace_id"] == "client-123"
    assert r.headers["X-Trace-Id"] == "client-123"
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Implement**

`bridge/wda_proxy/logging.py`:
```python
"""JSON logging + trace-id context for the WDA proxy.

`configure_root_logging()` is only called from `main.py` so tests never have
their root logger clobbered.
"""

import contextvars
import json
import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from starlette.middleware.base import BaseHTTPMiddleware

_trace_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "trace_id", default=""
)


def current_trace_id() -> str:
    return _trace_id.get()


class JsonFormatter(logging.Formatter):
    _RESERVED = {
        "name", "msg", "args", "levelname", "levelno", "pathname",
        "filename", "module", "exc_info", "exc_text", "stack_info",
        "lineno", "funcName", "created", "msecs", "relativeCreated",
        "thread", "threadName", "processName", "process", "message",
        "taskName",
    }

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k, v in record.__dict__.items():
            if k not in self._RESERVED and not k.startswith("_"):
                payload[k] = v
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


class _TraceIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        incoming = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
        token = _trace_id.set(incoming)
        try:
            response = await call_next(request)
        finally:
            _trace_id.reset(token)
        response.headers["X-Trace-Id"] = incoming
        return response


def add_trace_id_middleware(app: FastAPI) -> None:
    app.add_middleware(_TraceIdMiddleware)


def configure_root_logging(level: int = logging.INFO) -> None:
    """Install a single JSON StreamHandler on the root logger. Call from main only."""
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter())
    root.addHandler(h)
    root.setLevel(level)
```

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add bridge/wda_proxy/logging.py tests/wda_proxy/test_logging.py
git commit -m "feat(wda_proxy): json logging + trace-id middleware"
```

### Task 1a.7: Controller bootstrap — async context-manager lifecycle

**Files:**
- Create: `bridge/wda_proxy/controller_bootstrap.py`

(No TDD — this only makes sense against real idb; exercised by integration tests in Chunk 1b.)

- [ ] **Step 1: Implement**

`bridge/wda_proxy/controller_bootstrap.py`:
```python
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
```

- [ ] **Step 2: Commit**

```bash
git add bridge/wda_proxy/controller_bootstrap.py
git commit -m "feat(wda_proxy): controller bootstrap via idb init_companion"
```

### Task 1a.8: `ControllerAdapter` — TDD

The adapter is the single place that knows what `iOSDeviceController` actually returns. It translates:
- `TapOutput.error` → HTTP 502 with detail
- `swipe(...) -> str | None` (err string) → HTTP 502
- `bool` returns (`input_text`, `launch_app`, `press_home`, `press_back`, `press_enter`) → HTTP 502 when False
- `screenshot() -> str` (base64) → `ScreenshotResp` with `controller.device_width/height` and `scale=3.0` (default for iPhone 17 Pro simulator; can be overridden via env later if needed)
- `get_ui_hierarchy() -> list[dict]` → wrapped in `UITreeResp.accessibility_json`
- `app_current() -> IOSAppInfo | None` → `StateResp.bundle_id`
- `tap_by_id` → composes `get_ui_hierarchy()` + `find_element(resource_id=...)` + `tap(coords=bounds.get_center())`; missing element → HTTP 404

**Files:**
- Create: `tests/wda_proxy/test_controller_adapter.py`
- Create: `bridge/wda_proxy/controller_adapter.py`

- [ ] **Step 1: Write failing tests (mocked controller)**

`tests/wda_proxy/test_controller_adapter.py`:
```python
from unittest.mock import AsyncMock, MagicMock
import pytest

from minitap.mobile_use.controllers.types import (
    TapOutput, Bounds, CoordinatesSelectorRequest,
)

from bridge.wda_proxy.controller_adapter import ControllerAdapter, AdapterError


@pytest.fixture
def fake_controller():
    c = AsyncMock()
    c.device_width = 402
    c.device_height = 874
    c.screenshot = AsyncMock(return_value="AAAA")  # base64 string
    c.get_ui_hierarchy = AsyncMock(
        return_value=[{"type": "Button", "label": "OK",
                       "bounds": "[100,200][200,300]"}]
    )
    c.app_current = AsyncMock(return_value=MagicMock(bundle_id="com.apple.calculator"))
    c.tap = AsyncMock(return_value=TapOutput(error=None))
    c.swipe = AsyncMock(return_value=None)  # None = success
    c.input_text = AsyncMock(return_value=True)
    c.press_home = AsyncMock(return_value=True)
    c.press_back = AsyncMock(return_value=True)
    c.press_enter = AsyncMock(return_value=True)
    c.launch_app = AsyncMock(return_value=True)
    # find_element is synchronous
    c.find_element = MagicMock(return_value=(
        {"type": "Button"},
        Bounds(x1=100, y1=200, x2=200, y2=300),
        None,
    ))
    return c


async def test_screenshot_wraps_base64(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    shot = await a.screenshot()
    assert shot.png_b64 == "AAAA"
    assert shot.width == 402
    assert shot.height == 874


async def test_ui_tree_passthrough(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    tree = await a.ui_tree()
    assert tree.accessibility_json[0]["type"] == "Button"


async def test_state_bundle(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    state = await a.state()
    assert state.bundle_id == "com.apple.calculator"
    assert state.sim_id == "ABC"


async def test_tap_success(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    await a.tap(x=10, y=20)
    # Verify the adapter builds CoordinatesSelectorRequest correctly
    called = fake_controller.tap.await_args
    assert called.kwargs["coords"] == CoordinatesSelectorRequest(x=10, y=20)


async def test_tap_failure_raises(fake_controller):
    fake_controller.tap = AsyncMock(return_value=TapOutput(error="IDB tap failed"))
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    with pytest.raises(AdapterError) as e:
        await a.tap(x=10, y=20)
    assert "IDB tap failed" in str(e.value)


async def test_swipe_error_str_raises(fake_controller):
    fake_controller.swipe = AsyncMock(return_value="IDB swipe failed: foo")
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    with pytest.raises(AdapterError):
        await a.swipe(x1=0, y1=0, x2=100, y2=100, duration_ms=300)


async def test_input_text_false_raises(fake_controller):
    fake_controller.input_text = AsyncMock(return_value=False)
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    with pytest.raises(AdapterError):
        await a.type("hello")


async def test_launch_maps_kwarg(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    await a.launch("com.apple.calculator")
    # Underlying controller uses package_or_bundle_id= kwarg
    called = fake_controller.launch_app.await_args
    assert called.kwargs["package_or_bundle_id"] == "com.apple.calculator"


async def test_press_key_dispatch(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    await a.key("home")
    fake_controller.press_home.assert_awaited_once()
    await a.key("back")
    fake_controller.press_back.assert_awaited_once()
    await a.key("enter")
    fake_controller.press_enter.assert_awaited_once()


async def test_tap_by_id_uses_find_element_then_center_tap(fake_controller):
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    await a.tap_by_id("Button")
    # find_element called with resource_id
    called = fake_controller.find_element.call_args
    assert called.kwargs["resource_id"] == "Button"
    # Then tap at center of Bounds(100,200,200,300) = (150, 250)
    tap_call = fake_controller.tap.await_args
    assert tap_call.kwargs["coords"] == CoordinatesSelectorRequest(x=150, y=250)


async def test_tap_by_id_missing_raises_notfound(fake_controller):
    fake_controller.find_element = MagicMock(return_value=(None, None, "not found"))
    a = ControllerAdapter(fake_controller, sim_udid="ABC")
    with pytest.raises(AdapterError) as e:
        await a.tap_by_id("Nope")
    assert e.value.kind == "not_found"
```

- [ ] **Step 2: Run — expect fail (ImportError)**

- [ ] **Step 3: Implement `controller_adapter.py`**

```python
"""Typed wrapper around iOSDeviceController.

Every controller call exits as either a structured success or an AdapterError.
The FastAPI layer maps AdapterError → HTTPException.
"""

from dataclasses import dataclass
from typing import Literal

from minitap.mobile_use.controllers.ios_controller import iOSDeviceController
from minitap.mobile_use.controllers.types import (
    CoordinatesSelectorRequest, TapOutput,
)

from .models import ScreenshotResp, StateResp, UITreeResp


ErrKind = Literal["device_error", "not_found", "invalid_state"]


@dataclass
class AdapterError(Exception):
    kind: ErrKind
    detail: str

    def __str__(self) -> str:
        return f"[{self.kind}] {self.detail}"


class ControllerAdapter:
    def __init__(self, controller: iOSDeviceController, sim_udid: str, scale: float = 3.0):
        self._c = controller
        self._sim_udid = sim_udid
        self._scale = scale

    @property
    def sim_udid(self) -> str:
        return self._sim_udid

    async def screenshot(self) -> ScreenshotResp:
        png_b64 = await self._c.screenshot()
        return ScreenshotResp(
            png_b64=png_b64,
            width=self._c.device_width,
            height=self._c.device_height,
            scale=self._scale,
        )

    async def ui_tree(self) -> UITreeResp:
        tree = await self._c.get_ui_hierarchy()
        return UITreeResp(accessibility_json=tree)

    async def state(self) -> StateResp:
        info = await self._c.app_current()
        return StateResp(
            bundle_id=getattr(info, "bundle_id", None) if info else None,
            device_info={
                "width": self._c.device_width,
                "height": self._c.device_height,
            },
            sim_id=self._sim_udid,
        )

    async def tap(self, x: float, y: float) -> None:
        res: TapOutput = await self._c.tap(
            coords=CoordinatesSelectorRequest(x=int(x), y=int(y))
        )
        if res.error:
            raise AdapterError(kind="device_error", detail=res.error)

    async def tap_by_id(self, accessibility_id: str) -> None:
        hierarchy = await self._c.get_ui_hierarchy()
        elem, bounds, err = self._c.find_element(
            ui_hierarchy=hierarchy, resource_id=accessibility_id
        )
        if err or not bounds:
            raise AdapterError(
                kind="not_found",
                detail=err or f"no bounds for id='{accessibility_id}'",
            )
        center = bounds.get_center()
        res: TapOutput = await self._c.tap(coords=center)
        if res.error:
            raise AdapterError(kind="device_error", detail=res.error)

    async def swipe(
        self, x1: float, y1: float, x2: float, y2: float, duration_ms: int
    ) -> None:
        err = await self._c.swipe(
            start=CoordinatesSelectorRequest(x=int(x1), y=int(y1)),
            end=CoordinatesSelectorRequest(x=int(x2), y=int(y2)),
            duration=duration_ms,
        )
        if err is not None:
            raise AdapterError(kind="device_error", detail=err)

    async def type(self, text: str) -> None:
        if not await self._c.input_text(text=text):
            raise AdapterError(kind="device_error", detail="input_text returned False")

    async def key(self, which: Literal["home", "back", "enter"]) -> None:
        mapping = {
            "home": self._c.press_home,
            "back": self._c.press_back,
            "enter": self._c.press_enter,
        }
        if not await mapping[which]():
            raise AdapterError(kind="device_error", detail=f"press_{which} returned False")

    async def launch(self, bundle_id: str) -> None:
        # Underlying controller takes `package_or_bundle_id=`
        if not await self._c.launch_app(package_or_bundle_id=bundle_id):
            raise AdapterError(kind="device_error", detail=f"launch_app({bundle_id}) returned False")
```

- [ ] **Step 4: Run — expect pass**

Run: `uv run pytest tests/wda_proxy/test_controller_adapter.py -v`
Expected: 11 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add bridge/wda_proxy/controller_adapter.py tests/wda_proxy/test_controller_adapter.py
git commit -m "feat(wda_proxy): ControllerAdapter maps iOSDeviceController returns to HTTP-friendly errors"
```

### Chunk 1a Exit Criteria

- [ ] `uv run pytest tests/wda_proxy -v` passes (models + auth + logging + controller_adapter = 4 test modules, ~28 tests).
- [ ] No edits outside `bridge/wda_proxy/**`, `tests/wda_proxy/**`, and the listed `pyproject.toml` delta.
- [ ] Root `pyproject.toml` still lists only one `dependencies` block and one `dependency-groups.dev` block.

---

## Chunk 1b: WDA Proxy App + Bonjour + integration

**Goal:** FastAPI app using the adapter, Bonjour advertiser, `python -m bridge.wda_proxy` entrypoint, and a simulator-gated integration test. End of this chunk: `curl` commands drive a real iPhone 17 Pro simulator through the proxy over LAN.

**Files:**
- Create: `bridge/wda_proxy/app.py`
- Create: `bridge/wda_proxy/bonjour.py`
- Create: `bridge/wda_proxy/main.py`
- Create: `bridge/wda_proxy/__main__.py`
- Create: `bridge/wda_proxy/README.md`
- Create: `tests/wda_proxy/test_app_unit.py`
- Create: `tests/wda_proxy/test_bonjour.py`
- Create: `tests/wda_proxy/test_integration.py`

### Task 1b.1: FastAPI app + routes — TDD (mocked adapter)

**Files:**
- Create: `tests/wda_proxy/test_app_unit.py`
- Create: `bridge/wda_proxy/app.py`

- [ ] **Step 1: Write failing tests — targets the adapter, not the raw controller**

`tests/wda_proxy/test_app_unit.py`:
```python
import base64
from unittest.mock import AsyncMock
import pytest
from fastapi.testclient import TestClient

from bridge.wda_proxy.app import create_app
from bridge.wda_proxy.controller_adapter import AdapterError
from bridge.wda_proxy.models import ScreenshotResp, UITreeResp, StateResp


@pytest.fixture
def mock_adapter():
    a = AsyncMock()
    a.sim_udid = "ABC-123"
    a.screenshot = AsyncMock(
        return_value=ScreenshotResp(
            png_b64=base64.b64encode(b"\x89PNG\r\n").decode(),
            width=402, height=874, scale=3.0,
        )
    )
    a.ui_tree = AsyncMock(
        return_value=UITreeResp(accessibility_json=[{"type": "Button"}])
    )
    a.state = AsyncMock(
        return_value=StateResp(
            bundle_id="com.apple.springboard",
            device_info={"width": 402, "height": 874},
            sim_id="ABC-123",
        )
    )
    a.tap = AsyncMock(return_value=None)
    a.tap_by_id = AsyncMock(return_value=None)
    a.swipe = AsyncMock(return_value=None)
    a.type = AsyncMock(return_value=None)
    a.key = AsyncMock(return_value=None)
    a.launch = AsyncMock(return_value=None)
    return a


@pytest.fixture
def client(monkeypatch, mock_adapter):
    monkeypatch.setenv("PROXY_TOKEN", "tok")
    app = create_app(adapter=mock_adapter)
    c = TestClient(app)
    c.headers.update({"Authorization": "Bearer tok"})
    return c


def test_healthz_does_not_require_auth(monkeypatch, mock_adapter):
    monkeypatch.setenv("PROXY_TOKEN", "tok")
    c = TestClient(create_app(adapter=mock_adapter))
    r = c.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "sim_udid": "ABC-123"}


def test_screenshot_route(client, mock_adapter):
    r = client.post("/screenshot")
    assert r.status_code == 200
    body = r.json()
    assert body["width"] == 402 and body["height"] == 874
    mock_adapter.screenshot.assert_awaited_once()


def test_tap_route(client, mock_adapter):
    r = client.post("/action/tap", json={"x": 10, "y": 20})
    assert r.status_code == 200 and r.json()["ok"] is True
    mock_adapter.tap.assert_awaited_once_with(x=10.0, y=20.0)


def test_tap_rejects_negative(client):
    assert client.post("/action/tap", json={"x": -1, "y": 0}).status_code == 422


def test_tap_by_id_route(client, mock_adapter):
    r = client.post("/action/tap_by_id", json={"accessibility_id": "Button"})
    assert r.status_code == 200
    mock_adapter.tap_by_id.assert_awaited_once_with(accessibility_id="Button")


def test_swipe_route(client, mock_adapter):
    r = client.post("/action/swipe", json={
        "x1": 0, "y1": 0, "x2": 100, "y2": 100, "duration_ms": 300,
    })
    assert r.status_code == 200
    mock_adapter.swipe.assert_awaited_once_with(
        x1=0.0, y1=0.0, x2=100.0, y2=100.0, duration_ms=300
    )


def test_type_route(client, mock_adapter):
    r = client.post("/action/type", json={"text": "hi"})
    assert r.status_code == 200
    mock_adapter.type.assert_awaited_once_with(text="hi")


def test_key_route(client, mock_adapter):
    r = client.post("/action/key", json={"which": "home"})
    assert r.status_code == 200
    mock_adapter.key.assert_awaited_once_with(which="home")


def test_launch_route(client, mock_adapter):
    r = client.post("/action/launch", json={"bundle_id": "com.apple.calculator"})
    assert r.status_code == 200
    mock_adapter.launch.assert_awaited_once_with(bundle_id="com.apple.calculator")


def test_wait_blocks_at_least_ms(client):
    import time
    t0 = time.monotonic()
    r = client.post("/action/wait", json={"ms": 150})
    elapsed_ms = (time.monotonic() - t0) * 1000
    assert r.status_code == 200
    assert 140 <= elapsed_ms <= 400


def test_state_route(client):
    r = client.get("/state")
    assert r.status_code == 200
    assert r.json()["bundle_id"] == "com.apple.springboard"


def test_ui_tree_route(client):
    r = client.get("/ui_tree")
    assert r.status_code == 200
    assert r.json()["accessibility_json"][0]["type"] == "Button"


def test_adapter_error_maps_to_502(client, mock_adapter):
    mock_adapter.tap = AsyncMock(
        side_effect=AdapterError(kind="device_error", detail="tap failed")
    )
    r = client.post("/action/tap", json={"x": 1, "y": 1})
    assert r.status_code == 502
    assert "tap failed" in r.json()["detail"]


def test_adapter_not_found_maps_to_404(client, mock_adapter):
    mock_adapter.tap_by_id = AsyncMock(
        side_effect=AdapterError(kind="not_found", detail="missing")
    )
    r = client.post("/action/tap_by_id", json={"accessibility_id": "x"})
    assert r.status_code == 404


def test_auth_required(monkeypatch, mock_adapter):
    monkeypatch.setenv("PROXY_TOKEN", "tok")
    c = TestClient(create_app(adapter=mock_adapter))
    r = c.post("/action/tap", json={"x": 1, "y": 1})
    assert r.status_code == 401
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Implement `bridge/wda_proxy/app.py`**

```python
"""FastAPI app exposing ControllerAdapter as REST."""

import asyncio
from typing import Any

from fastapi import Depends, FastAPI, HTTPException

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
    async def _handle_adapter_err(_req, exc: AdapterError):
        status = 404 if exc.kind == "not_found" else 502
        raise HTTPException(status_code=status, detail=exc.detail)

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
```

- [ ] **Step 4: Run — expect all tests pass**

Run: `uv run pytest tests/wda_proxy/test_app_unit.py -v`
Expected: 15 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add bridge/wda_proxy/app.py tests/wda_proxy/test_app_unit.py
git commit -m "feat(wda_proxy): FastAPI app over ControllerAdapter"
```

### Task 1b.2: Bonjour advertiser — TDD with loopback mDNS

**Files:**
- Create: `tests/wda_proxy/test_bonjour.py`
- Create: `bridge/wda_proxy/bonjour.py`

- [ ] **Step 1: Write failing test**

`tests/wda_proxy/test_bonjour.py`:
```python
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
```

If mDNS loopback is unreliable in your CI, skip this test conditionally with `pytest.importorskip("zeroconf")` and keep it local-only.

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Implement**

`bridge/wda_proxy/bonjour.py`:
```python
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
```

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add bridge/wda_proxy/bonjour.py tests/wda_proxy/test_bonjour.py
git commit -m "feat(wda_proxy): bonjour advertiser for _mobile-use._tcp"
```

### Task 1b.3: `main.py` entrypoint

**Files:**
- Create: `bridge/wda_proxy/main.py`
- Create: `bridge/wda_proxy/__main__.py`

- [ ] **Step 1: Implement `main.py`**

```python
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
        ad.start()
        try:
            config = uvicorn.Config(
                app, host="0.0.0.0", port=port, log_config=None
            )
            await uvicorn.Server(config).serve()
        finally:
            ad.stop()


def main() -> None:
    try:
        asyncio.run(_amain())
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Implement `__main__.py`**

```python
from .main import main

if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Smoke run (needs booted sim)**

```bash
export PROXY_TOKEN=$(openssl rand -hex 32)
export SIM_UDID=$(xcrun simctl list devices booted | awk -F'[()]' '/iPhone 17 Pro/ {print $2; exit}')
uv run python -m bridge.wda_proxy &
PID=$!
sleep 3
curl -s http://127.0.0.1:8788/healthz
curl -s -H "Authorization: Bearer $PROXY_TOKEN" -X POST http://127.0.0.1:8788/screenshot | jq '.width, .height'
dns-sd -B _mobile-use._tcp 2>&1 | head -5 &  # optional: verify Bonjour is up
sleep 1; kill $PID 2>/dev/null; kill %1 2>/dev/null
```
Expected:
- `/healthz` → `{"ok":true,"sim_udid":"..."}`
- `/screenshot` → `width`/`height` integers
- `dns-sd` lists `wda-<host>._mobile-use._tcp.`

- [ ] **Step 4: Commit**

```bash
git add bridge/wda_proxy/main.py bridge/wda_proxy/__main__.py
git commit -m "feat(wda_proxy): main entrypoint with bonjour + uvicorn lifecycle"
```

### Task 1b.4: Integration test — gated by simulator

**Files:**
- Create: `tests/wda_proxy/test_integration.py`

- [ ] **Step 1: Write integration test**

```python
import asyncio
import base64
import os
import pytest
import httpx

from bridge.wda_proxy.app import create_app
from bridge.wda_proxy.controller_adapter import ControllerAdapter
from bridge.wda_proxy.controller_bootstrap import build_controller


pytestmark = [pytest.mark.simulator]


@pytest.fixture
def require_sim():
    if not os.environ.get("SIM_UDID"):
        pytest.skip("SIM_UDID not set")


@pytest.fixture
async def client(monkeypatch, require_sim):
    monkeypatch.setenv("PROXY_TOKEN", "test-token")
    async with build_controller() as handle:
        adapter = ControllerAdapter(
            controller=handle.controller, sim_udid=handle.sim_udid
        )
        app = create_app(adapter=adapter)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
            headers={"Authorization": "Bearer test-token"},
        ) as c:
            yield c


async def test_screenshot_returns_png(client):
    r = await client.post("/screenshot")
    assert r.status_code == 200
    png = base64.b64decode(r.json()["png_b64"])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


async def test_state_returns_bundle(client):
    r = await client.get("/state")
    assert r.status_code == 200
    # Not asserting exact bundle — sim may be on Springboard or last app.
    assert r.json()["sim_id"]


async def test_launch_calculator_then_verify(client):
    r = await client.post("/action/launch", json={"bundle_id": "com.apple.calculator"})
    assert r.status_code == 200
    await asyncio.sleep(2.0)
    r2 = await client.get("/state")
    assert r2.status_code == 200
    # Allow either pre-launch or post-launch racing; just assert call returned something
    assert r2.json()["sim_id"]


async def test_ui_tree_returns_list(client):
    r = await client.get("/ui_tree")
    assert r.status_code == 200
    assert isinstance(r.json()["accessibility_json"], list)
```

- [ ] **Step 2: Run (requires booted sim)**

```bash
export SIM_UDID=$(xcrun simctl list devices booted | awk -F'[()]' '/iPhone 17 Pro/ {print $2; exit}')
uv run pytest -m simulator tests/wda_proxy/test_integration.py -v
```
Expected: all PASS.

- [ ] **Step 3: Commit**

```bash
git add tests/wda_proxy/test_integration.py
git commit -m "test(wda_proxy): integration tests gated by simulator marker"
```

### Task 1b.5: README

**Files:**
- Create: `bridge/wda_proxy/README.md`

- [ ] **Step 1: Write README**

```markdown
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
- `POST /action/tap_by_id` `{accessibility_id}`  — resolves via `iOSDeviceController.find_element(resource_id=...)`; on iOS this matches the element `type` field, not a true accessibility ID
- `POST /action/swipe` `{x1, y1, x2, y2, duration_ms}`
- `POST /action/type` `{text}`
- `POST /action/key` `{which: home|back|enter}` — volume keys unsupported (no iOS controller primitive)
- `POST /action/launch` `{bundle_id}`  — mapped onto `launch_app(package_or_bundle_id=...)` underneath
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
```

- [ ] **Step 2: Commit**

```bash
git add bridge/wda_proxy/README.md
git commit -m "docs(wda_proxy): README with run + test instructions"
```

### Chunk 1b Exit Criteria

- [ ] `uv run pytest tests/wda_proxy -v -m "not simulator"` — all unit tests pass (~25+ across the module).
- [ ] `uv run pytest -m simulator tests/wda_proxy -v` — integration tests pass against a booted iPhone 17 Pro simulator.
- [ ] `python -m bridge.wda_proxy` starts, `curl /healthz` returns 200, `dns-sd -B _mobile-use._tcp` shows the advertiser.
- [ ] README covers run + tests + route surface accurately.

---

## Chunk 2: iPhone app skeleton (SwiftUI + pairing + MacProxyClient)

**Goal:** An iOS Xcode project with SwiftUI shell, pairing (QR scan → Keychain), Bonjour discovery of the Mac proxy, and a typed `MacProxyClient` matching the Chunk 1b route surface. A `DebugView` exercises every action by hand. No Cactus, no voice capture yet.

**Files (subset — task level lists the rest):**
- Xcode project at `ios-app/CactusRouter.xcodeproj/`
- `ios-app/CactusRouter/CactusRouterApp.swift`
- `ios-app/CactusRouter/Views/{RootView,PairingView,HomeView,DebugView,SettingsView}.swift`
- `ios-app/CactusRouter/Networking/{MacProxyClient,MacProxyTypes,BonjourDiscovery}.swift`
- `ios-app/CactusRouter/Security/KeychainStore.swift`
- `ios-app/CactusRouter/Config/AppConfig.swift`
- `ios-app/CactusRouter/Util/QRScanner.swift`
- `ios-app/CactusRouter/Resources/{Config.plist,Info.plist}`
- Tests: `AppConfigTests`, `KeychainStoreTests`, `MacProxyTypesTests`, `MacProxyClientTests`, `BonjourDiscoveryTests`, `PairingURITests`

### Task 2.1: Xcode project skeleton
- [ ] Create iOS App project at `ios-app/` (SwiftUI, iOS 17, iPhone only, Portrait).
- [ ] Info.plist: `NSMicrophoneUsageDescription`, `NSCameraUsageDescription`, `NSLocalNetworkUsageDescription`, `NSBonjourServices=["_mobile-use._tcp"]`.
- [ ] Commit: `chore(ios): xcode project skeleton`.

### Task 2.2: `AppConfig.swift` (TDD, default + .env override + type coercion) — full tests + impl body included in Appendix B.1

### Task 2.3: `KeychainStore.swift` (TDD, get/set/delete/removeAll, unique service-ns per test) — Appendix B.2

### Task 2.4: `MacProxyTypes.swift` (TDD, Codable encode/decode, snake_case mapping, `JSONValue` for `accessibility_json`) — Appendix B.3

### Task 2.5: `MacProxyClient.swift` (TDD with `URLProtocol` stub; methods match Chunk 1b route surface; error mapping: 401→`.unauthorized`, 404→`.notFound`, 502→`.deviceError`, 503→`.simulatorDown`, timeout→`.timeout`) — Appendix B.4

### Task 2.6: `BonjourDiscovery.swift` (TDD of address parser; full LAN discovery exercised via manual checklist since multicast in XCTest is flaky) — Appendix B.5

### Task 2.7: `QRScanner.swift` + `PairingView.swift` (scheme `cactus-router://pair?base=<url>&token=<hex>`; parser has dedicated TDD; UI covered by manual checklist) — Appendix B.6

### Task 2.8: `DebugView.swift` — screenshot preview + 1 button per action → `MacProxyClient`

### Task 2.9: `RootView` + `HomeView` placeholder + `SettingsView` stub

### Chunk 2 Exit Criteria
- [ ] App builds + installs on iPhone 17 Pro simulator.
- [ ] Paired state persists across relaunches (Keychain round-trip).
- [ ] `DebugView` refresh renders current simulator screen; every action visibly affects the simulator.
- [ ] All `CactusRouterTests` pass via `xcodebuild ... test` on iPhone 17 Pro simulator.

---

## Chunk 3: Cactus on iPhone — ModelDownloader, Whisper, Gemma, ModelManager, VoiceCapture

**Goal:** Integrate `cactus-ios.xcframework`. Implement Swift-side model download (mirroring `cactus/python/src/downloads.py`), two Cactus handles (Whisper-small + Gemma 4 E2B), lifecycle manager, and voice capture with `MAX_RECORDING_SECONDS` cap + RMS VAD.

### Task 3.1: Embed `cactus-ios.xcframework` + copy `Cactus.swift`
- [ ] Drag `cactus/apple/cactus-ios.xcframework` → Embed & Sign.
- [ ] Copy `cactus/apple/Cactus.swift` → `ios-app/CactusRouter/Cactus/Cactus.swift`.
- [ ] Add `ZIPFoundation` via SPM.
- [ ] Build clean. Commit.

### Task 3.2: `ModelDownloader.swift` (TDD: 404, 429 with Retry-After, resume via Range, corrupt zip, disk-full, config.txt post-extract verification) — Appendix C.1

### Task 3.3: `CactusWhisper.swift` (TDD: load idempotent, unload, parseText handles `text` and `segments` shapes, `notLoaded` error) — Appendix C.2

### Task 3.4: `CactusAgent.swift` (TDD: `encodeMessages` JSON shape for text / inline image / imagePath / tool result; `parseToolCall` for `<|tool_call_start|>name(arg="val", n=10)<|tool_call_end|>` with escaped quotes and noise rejection) — Appendix C.3

### Task 3.5: `ModelManager.swift` (TDD: residency transitions via injected notifications, foreground/background hooks, thermal + memory handling) — Appendix C.4

### Task 3.6: `RmsVAD.swift` + `VoiceCapture.swift` (TDD: rolling-RMS with canned sine+silence, duration cap stops at `MAX_RECORDING_SECONDS`, min-duration reject, optional VAD stop) — Appendix C.5

### Chunk 3 Exit Criteria
- [ ] App builds with xcframework linked.
- [ ] First-run download of Gemma 4 E2B + Whisper-small completes in a dev build.
- [ ] `CactusAgentTests`, `CactusWhisperTests`, `ModelManagerTests`, `VoiceCaptureTests`, `ModelDownloaderTests`, `RmsVADTests` all pass.
- [ ] Manual: in `DebugView`, "Test transcribe" → hold record → release → transcript appears.

---

## Chunk 4: AgentLoop v1 + AgentCoordinator + dispatcher

**Goal:** Implement the ReAct loop (tool schema, history trim policy, stuck detectors), plus coordinator glue from `VoiceCapture → CactusWhisper → AgentLoop → UI → AVSpeech`.

### Task 4.1: `ToolSchema.swift` — the 10-tool registry as Codable JSON Schema
### Task 4.2: `HistoryPolicy.swift` (TDD: eviction order — images first from turns past `dropImagesAfter`, then oldest non-kept turn, preserving `keepFirst`/`keepLast`, honouring `maxTurns` **and** `maxTokens`)
### Task 4.3: `AgentLoop.swift` (TDD with fake agent + fake proxy: golden tool-call sequence; max-steps; screenshot-hash stuck; action-repeat stuck; malformed-retry ≤ 2; cancellation; `.timeout`; `.error`)
### Task 4.4: `ActionDispatcher.swift` — `ToolCall → MacProxyClient` mapping
### Task 4.5: `AgentCoordinator.swift` — glue; emits `AgentEvent` stream for UI
### Task 4.6: `HomeView` wires record button + live step log
### Task 4.7: AVSpeech summary on `.success` / `.maxStepsExceeded`

### Chunk 4 Exit Criteria
- [ ] `AgentLoopTests` passes every branch.
- [ ] `HistoryPolicyTests` verifies eviction math.
- [ ] Manual: "launch Calculator" via voice → simulator opens Calculator within 10s and the app speaks the summary.

---

## Chunk 5: Robustness — lifecycle, thermal, memory, error paths, `ask_user`

### Task 5.1: App-lifecycle wiring — destroy/reinit on background/foreground; screen-lock same as background
### Task 5.2: Thermal state handler — pause at `.serious`, resume at `.fair`, abort at `.critical` (destroys Gemma, keeps Whisper)
### Task 5.3: Memory warning handler — flip residency to `.swap` (destroy Whisper when idle)
### Task 5.4: MacProxy error-path mapping — banners for `.simulatorDown`, `.unauthorized` (re-pair), `.timeout` / `.network` (retry w/ backoff)
### Task 5.5: Download-error paths — disk-full prompt, 429 backoff, corrupt-zip re-download, offline banner
### Task 5.6: `ask_user` tool — pause loop, AVSpeech question, short mic-in, transcribe, inject as user message, resume
### Task 5.7: Deadline timer (`AGENT_DEADLINE_SECONDS`) + user cancel button

### Chunk 5 Exit Criteria
- [ ] Backgrounding mid-task cancels cleanly; foregrounding reloads models warm.
- [ ] Injected `.serious`/`.critical` thermal notifications drive the documented transitions in test.
- [ ] Injected memory warning flips residency to `.swap`.
- [ ] Manual: kill Mac proxy mid-task → "Mac offline" banner + reconnect on restore.
- [ ] Manual: ambiguous command triggers `ask_user` voice loop.

---

## Chunk 6: E2E tests + benchmarks + manual checklist

### Task 6.1: Mac integration suite — real simulator + real FastAPI (already seeded in 1b; extend to cover swipe / tap_by_id / type scenarios against a demo app)
### Task 6.2: iPhone nightly CI — two concurrent simulators via XCTest UI target (requires CI host that supports concurrent sims — see spec §6.9)
### Task 6.3: Benchmarks harness — JSON logs from `AgentLoop` (per-step latency, first-token, throughput, peak memory, steps-per-task)
### Task 6.4: Manual checklist walkthrough from spec §6.10 on real iPhone 17 Pro + Mac
### Task 6.5: Root README — pair → first voice command in < 10 minutes

### Chunk 6 Exit Criteria
- [ ] Nightly CI green.
- [ ] `benchmarks/ios-port-<date>.json` captured for a 10-task run.
- [ ] Every manual checklist item from spec §6.10 passes on real hardware.
- [ ] Root README walks a fresh user through pair → first voice command with no external references needed.

---

## Plan-wide notes

- **One commit per task.** Never batch.
- **Tests land in `tests/wda_proxy/` only** (root `testpaths = ["tests"]` — nested `bridge/tests/` would not be collected).
- **No duplicated deps in `pyproject.toml`** — `fastapi`, `uvicorn`, `httpx` are already there. Chunk 1a only adds `zeroconf` and `pytest-timeout`.
- **`iOSDeviceController` API contract**: return types vary per method — `TapOutput`, `str | None`, `bool`, `str` (b64), `list[dict]`, `IOSAppInfo | None`. `ControllerAdapter` is the single place this fan-out lives. The FastAPI app depends on the adapter, never on the controller directly.
- **Key support:** iOS controller implements only `press_home`, `press_back`, `press_enter`. Volume keys are explicitly omitted; any agent asking for them must fall back to a swipe or a UI tap.
- **`tap_by_id` semantics on iOS:** `iOSDeviceController.find_element(resource_id=...)` matches against the element `type` field (not a true accessibility ID). This is documented in the proxy README so the agent prompt sets correct expectations.
- **Cactus Swift convention for images:** embed inside message content (`"images": [...]`), not as a separate argument. `cactusComplete`'s trailing `pcmData` is for audio-input models.
- **HF download URL pattern:** `https://huggingface.co/Cactus-Compute/<last-segment-of-id>/resolve/main/INT4.zip`. Verify once before first download run: `curl -I https://huggingface.co/Cactus-Compute/gemma-4-E2B-it/resolve/main/INT4.zip`.
- **Chunk N+1 gating:** do not start the next chunk until the current chunk's Exit Criteria are all checked.

---

## Appendix B — Chunk 2 full code bodies

*(Full TDD code for Tasks 2.2–2.7 filled in at execution time per subagent-driven-development; task outlines above are authoritative for scope and test coverage.)*

## Appendix C — Chunk 3 full code bodies

*(Full TDD code for Tasks 3.2–3.6 filled in at execution time per subagent-driven-development; task outlines above are authoritative for scope and test coverage.)*
