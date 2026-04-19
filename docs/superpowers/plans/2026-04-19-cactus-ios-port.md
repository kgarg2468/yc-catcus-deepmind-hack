# Cactus iOS Port Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Port the voice-controlled phone automation stack (`Pocket → Cactus → mobile-use`) to a self-contained iOS app. iPhone runs Whisper-small (STT) and Gemma 4 E2B (agent) on-device; Mac becomes a thin WDA/idb proxy that drives an iPhone 17 Pro simulator.

**Architecture:** iPhone owns voice capture, transcription, ReAct agent loop, and Cactus models. Mac exposes `minitap/mobile_use/controllers/ios_controller.py` behind a small FastAPI REST service. iPhone ↔ Mac over LAN via Bonjour + HTTP. Pocket is removed entirely; trigger is a local record button.

**Tech Stack:**
- **Mac:** Python 3.11, FastAPI, Uvicorn, `zeroconf`, existing `mobile-use` SDK
- **iPhone:** Swift 5.9+, SwiftUI, `cactus-ios.xcframework`, `ZIPFoundation`, `AVFoundation`, XCTest
- **Models:** `google/gemma-4-E2B-it` (int4, vision+tools, ~1.5GB), `openai/whisper-small` (int4, ~150MB)
- **Target device under test:** iPhone 17 Pro simulator booted on Mac via `xcrun simctl`

**Spec:** `/Users/xiao/Downloads/Wooly/docs/superpowers/specs/2026-04-19-cactus-ios-port-design.md`

**Repos:**
- Mac proxy: `/Users/xiao/Downloads/Wooly/bridge/` (extend existing dir)
- iPhone app: `/Users/xiao/Downloads/Wooly/ios-app/` (new, SPM-based Xcode project)
- Cactus source (reference only): `/Users/xiao/Downloads/Wooly/cactus/`
- mobile-use source (imported): `/Users/xiao/Downloads/Wooly/mobile-use/`

---

## Chunk Index

| Chunk | Scope | Maps to spec milestone |
|---|---|---|
| 1 | Mac WDA Proxy (FastAPI wrapper over mobile-use) | M1 |
| 2 | iPhone app skeleton: Xcode project, SwiftUI shell, Bonjour, pairing, MacProxyClient | M2 |
| 3 | Cactus on iPhone: model downloader, Whisper, Gemma agent, ModelManager, VoiceCapture | M3 |
| 4 | AgentLoop v1: tool schema, ReAct, history policy, coordinator glue | M4 |
| 5 | Robustness: lifecycle, thermal, memory, error paths, `ask_user` | M5 |
| 6 | E2E tests, benchmarks, manual checklist | M6 |

---

## Chunk 1: Mac WDA Proxy

**Goal of this chunk:** A FastAPI service on `:8788` that wraps `minitap.mobile_use.controllers.ios_controller.iOSDeviceController` and exposes screenshot / ui_tree / action REST endpoints. Advertised via Bonjour as `_mobile-use._tcp.local.`. Ships with curl-driven smoke tests against a booted iPhone 17 Pro simulator. Standalone-usable without any iPhone-side work.

**Files:**
- Create: `bridge/wda_proxy/__init__.py`
- Create: `bridge/wda_proxy/app.py` — FastAPI app + routes
- Create: `bridge/wda_proxy/models.py` — Pydantic request/response schemas
- Create: `bridge/wda_proxy/controller_bootstrap.py` — wires `iOSDeviceController` from env
- Create: `bridge/wda_proxy/auth.py` — bearer-token dependency
- Create: `bridge/wda_proxy/bonjour.py` — `zeroconf` advertiser
- Create: `bridge/wda_proxy/logging.py` — JSON log with rotation + trace-id
- Create: `bridge/wda_proxy/main.py` — `uvicorn` entrypoint (`python -m bridge.wda_proxy`)
- Create: `bridge/wda_proxy/pyproject.toml` — dependencies declaration (inside existing repo; if root `pyproject.toml` already exists at `/Users/xiao/Downloads/Wooly/pyproject.toml`, amend there instead)
- Create: `bridge/wda_proxy/README.md` — how to run
- Create: `bridge/tests/wda_proxy/__init__.py`
- Create: `bridge/tests/wda_proxy/test_auth.py`
- Create: `bridge/tests/wda_proxy/test_models.py`
- Create: `bridge/tests/wda_proxy/test_app_unit.py` — mocked controller
- Create: `bridge/tests/wda_proxy/test_bonjour.py`
- Create: `bridge/tests/wda_proxy/test_integration.py` — real simulator, gated by `@pytest.mark.simulator`
- Modify: `/Users/xiao/Downloads/Wooly/pyproject.toml` — add `fastapi`, `uvicorn`, `zeroconf`, `httpx` dev, `pytest-asyncio` dev

### Task 1.1: Scaffolding — verify prerequisites and workspace state

**Files:** none (verification only)

- [ ] **Step 1: Verify Python version**

Run: `python3 --version`
Expected: `Python 3.11.x` or `Python 3.12.x`

- [ ] **Step 2: Confirm mobile-use SDK importable from repo root**

Run (from `/Users/xiao/Downloads/Wooly`):
```bash
uv run python -c "from minitap.mobile_use.controllers.ios_controller import iOSDeviceController; print('ok')"
```
Expected: `ok`

If it fails: install mobile-use locally per its README — `cd mobile-use && uv sync`.

- [ ] **Step 3: Boot iPhone 17 Pro simulator for later integration tests**

Run:
```bash
xcrun simctl list devices available | grep -i "iphone 17 pro"
xcrun simctl boot "iPhone 17 Pro" 2>/dev/null || true
xcrun simctl list devices booted
```
Expected: at least one booted iPhone 17 Pro sim. Note its UDID for `SIM_UDID` env var later.

- [ ] **Step 4: Commit nothing yet — this is verification only**

### Task 1.2: Add dependencies to the root `pyproject.toml`

**Files:**
- Modify: `/Users/xiao/Downloads/Wooly/pyproject.toml`

- [ ] **Step 1: Read current deps**

Run: `cat /Users/xiao/Downloads/Wooly/pyproject.toml`

- [ ] **Step 2: Add FastAPI + friends under `[project]` dependencies (or a new `bridge` extra if the root package is not meant to carry them)**

Add:
```toml
[project.optional-dependencies]
bridge = [
  "fastapi>=0.115",
  "uvicorn[standard]>=0.30",
  "zeroconf>=0.131",
  "pydantic>=2.7",
]

[tool.uv]
dev-dependencies = [
  "pytest>=8",
  "pytest-asyncio>=0.23",
  "httpx>=0.27",
  "anyio>=4",
]
```

- [ ] **Step 3: Run dependency sync**

Run: `uv sync --extra bridge`
Expected: resolves + installs without error.

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "chore: add fastapi/uvicorn/zeroconf deps for wda_proxy"
```

### Task 1.3: Create package layout (empty files)

**Files:** 10 empty stub files

- [ ] **Step 1: Create directories + empty files**

Run:
```bash
mkdir -p bridge/wda_proxy bridge/tests/wda_proxy
touch bridge/wda_proxy/__init__.py \
      bridge/wda_proxy/app.py \
      bridge/wda_proxy/models.py \
      bridge/wda_proxy/controller_bootstrap.py \
      bridge/wda_proxy/auth.py \
      bridge/wda_proxy/bonjour.py \
      bridge/wda_proxy/logging.py \
      bridge/wda_proxy/main.py \
      bridge/wda_proxy/README.md \
      bridge/tests/wda_proxy/__init__.py
```

- [ ] **Step 2: Commit the skeleton**

```bash
git add bridge/wda_proxy bridge/tests/wda_proxy
git commit -m "chore: scaffold bridge/wda_proxy package"
```

### Task 1.4: Pydantic schemas (models.py) — TDD

**Files:**
- Create: `bridge/tests/wda_proxy/test_models.py`
- Create: `bridge/wda_proxy/models.py`

- [ ] **Step 1: Write failing test for `TapReq`**

`bridge/tests/wda_proxy/test_models.py`:
```python
from pydantic import ValidationError
import pytest

from bridge.wda_proxy.models import (
    TapReq, SwipeReq, TypeReq, KeyReq, LaunchReq, WaitReq, TapByIdReq,
)

def test_tap_req_accepts_floats():
    req = TapReq(x=100.5, y=200.25)
    assert req.x == 100.5
    assert req.y == 200.25

def test_tap_req_rejects_negatives():
    with pytest.raises(ValidationError):
        TapReq(x=-1, y=0)

def test_swipe_req_requires_all_coords():
    with pytest.raises(ValidationError):
        SwipeReq(x1=0, y1=0)  # missing x2, y2

def test_swipe_req_default_duration():
    r = SwipeReq(x1=0, y1=0, x2=100, y2=100)
    assert r.duration_ms == 400

def test_type_req_nonempty():
    with pytest.raises(ValidationError):
        TypeReq(text="")

def test_key_enum_only():
    KeyReq(which="home")
    with pytest.raises(ValidationError):
        KeyReq(which="not_a_key")

def test_launch_req_bundle_format():
    LaunchReq(bundle_id="com.apple.Calculator")
    with pytest.raises(ValidationError):
        LaunchReq(bundle_id="no-dots-here")

def test_wait_req_positive():
    WaitReq(ms=500)
    with pytest.raises(ValidationError):
        WaitReq(ms=0)

def test_tap_by_id_requires_nonempty():
    TapByIdReq(accessibility_id="foo")
    with pytest.raises(ValidationError):
        TapByIdReq(accessibility_id="")
```

- [ ] **Step 2: Run tests — should fail with ImportError**

Run: `uv run pytest bridge/tests/wda_proxy/test_models.py -v`
Expected: `ModuleNotFoundError: No module named 'bridge.wda_proxy.models'` or similar.

- [ ] **Step 3: Implement `models.py`**

`bridge/wda_proxy/models.py`:
```python
"""Pydantic request/response schemas for the WDA proxy."""

from typing import Literal
from pydantic import BaseModel, Field, field_validator

Key = Literal[
    "home", "back", "enter", "escape", "volume_up", "volume_down"
]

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
    accessibility_json: dict

class StateResp(BaseModel):
    bundle_id: str | None
    device_info: dict
    sim_id: str | None

class ActionResp(BaseModel):
    ok: bool
    detail: str | None = None
```

- [ ] **Step 4: Run tests — expect pass**

Run: `uv run pytest bridge/tests/wda_proxy/test_models.py -v`
Expected: all 9 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add bridge/wda_proxy/models.py bridge/tests/wda_proxy/test_models.py
git commit -m "feat(wda_proxy): add pydantic request/response schemas"
```

### Task 1.5: Auth dependency (bearer token) — TDD

**Files:**
- Create: `bridge/tests/wda_proxy/test_auth.py`
- Create: `bridge/wda_proxy/auth.py`

- [ ] **Step 1: Write failing test**

`bridge/tests/wda_proxy/test_auth.py`:
```python
import os
import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

from bridge.wda_proxy.auth import require_bearer


def _app_with_guard(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("PROXY_TOKEN", "secret-xyz")
    app = FastAPI()

    @app.get("/ping", dependencies=[Depends(require_bearer)])
    def ping():
        return {"ok": True}

    return TestClient(app)


def test_missing_header_rejected(monkeypatch: pytest.MonkeyPatch):
    c = _app_with_guard(monkeypatch)
    r = c.get("/ping")
    assert r.status_code == 401

def test_wrong_token_rejected(monkeypatch: pytest.MonkeyPatch):
    c = _app_with_guard(monkeypatch)
    r = c.get("/ping", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401

def test_correct_token_accepted(monkeypatch: pytest.MonkeyPatch):
    c = _app_with_guard(monkeypatch)
    r = c.get("/ping", headers={"Authorization": "Bearer secret-xyz"})
    assert r.status_code == 200

def test_missing_env_token_fails_startup_fast(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PROXY_TOKEN", raising=False)
    app = FastAPI()

    @app.get("/ping", dependencies=[Depends(require_bearer)])
    def ping():
        return {"ok": True}

    c = TestClient(app)
    r = c.get("/ping", headers={"Authorization": "Bearer anything"})
    # Missing token env is a deploy misconfig — surface as 500, not 401
    assert r.status_code == 500
```

- [ ] **Step 2: Run — expect fail**

Run: `uv run pytest bridge/tests/wda_proxy/test_auth.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `auth.py`**

`bridge/wda_proxy/auth.py`:
```python
"""Bearer-token authentication dependency."""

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

Run: `uv run pytest bridge/tests/wda_proxy/test_auth.py -v`
Expected: 4 PASS.

- [ ] **Step 5: Commit**

```bash
git add bridge/wda_proxy/auth.py bridge/tests/wda_proxy/test_auth.py
git commit -m "feat(wda_proxy): add bearer-token auth dependency"
```

### Task 1.6: JSON logging + trace-id middleware — TDD

**Files:**
- Create: `bridge/tests/wda_proxy/test_logging.py`
- Create: `bridge/wda_proxy/logging.py`

- [ ] **Step 1: Write failing test**

`bridge/tests/wda_proxy/test_logging.py`:
```python
import json
import logging
import uuid
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bridge.wda_proxy.logging import add_trace_id_middleware, JsonFormatter


def test_json_formatter_emits_valid_json(caplog):
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("test.wda")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    with caplog.at_level(logging.INFO, logger="test.wda"):
        logger.info("hello", extra={"trace_id": "abc", "route": "/tap"})

    # format once manually so we don't depend on caplog's capture format
    rec = logger.makeRecord(
        "test.wda", logging.INFO, "x", 1, "hello", (),
        None, extra={"trace_id": "abc", "route": "/tap"},
    )
    out = JsonFormatter().format(rec)
    obj = json.loads(out)
    assert obj["msg"] == "hello"
    assert obj["trace_id"] == "abc"
    assert obj["route"] == "/tap"
    assert obj["level"] == "INFO"


def test_middleware_generates_trace_id_when_missing():
    app = FastAPI()
    add_trace_id_middleware(app)

    @app.get("/ping")
    def ping():
        from bridge.wda_proxy.logging import current_trace_id
        return {"trace_id": current_trace_id()}

    c = TestClient(app)
    r = c.get("/ping")
    assert r.status_code == 200
    tid = r.json()["trace_id"]
    uuid.UUID(tid)  # raises if not a UUID


def test_middleware_preserves_client_trace_id():
    app = FastAPI()
    add_trace_id_middleware(app)

    @app.get("/ping")
    def ping():
        from bridge.wda_proxy.logging import current_trace_id
        return {"trace_id": current_trace_id()}

    c = TestClient(app)
    r = c.get("/ping", headers={"X-Trace-Id": "client-supplied-123"})
    assert r.json()["trace_id"] == "client-supplied-123"
    assert r.headers["X-Trace-Id"] == "client-supplied-123"
```

- [ ] **Step 2: Run — expect fail**

Run: `uv run pytest bridge/tests/wda_proxy/test_logging.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `logging.py`**

`bridge/wda_proxy/logging.py`:
```python
"""JSON logging + trace-id context for the WDA proxy."""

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
    """Install a single JSON stream handler on the root logger."""
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter())
    root.addHandler(h)
    root.setLevel(level)
```

- [ ] **Step 4: Run — expect pass**

Run: `uv run pytest bridge/tests/wda_proxy/test_logging.py -v`
Expected: 3 PASS.

- [ ] **Step 5: Commit**

```bash
git add bridge/wda_proxy/logging.py bridge/tests/wda_proxy/test_logging.py
git commit -m "feat(wda_proxy): json logging + trace-id middleware"
```

### Task 1.7: Controller bootstrap — wires iOSDeviceController from env

**Files:**
- Create: `bridge/wda_proxy/controller_bootstrap.py`

(No TDD here — this is a thin factory that only makes sense against a real simulator. Tested via the integration test suite later.)

- [ ] **Step 1: Implement `controller_bootstrap.py`**

`bridge/wda_proxy/controller_bootstrap.py`:
```python
"""Construct an iOSDeviceController from environment variables.

Env:
  SIM_UDID       — booted iPhone 17 Pro simulator UDID (required)
  SIM_WIDTH      — device logical width in points (default 402 for iPhone 17 Pro)
  SIM_HEIGHT     — device logical height in points (default 874)
"""

import os
from dataclasses import dataclass

from minitap.mobile_use.clients.idb_client import IdbClientWrapper
from minitap.mobile_use.controllers.ios_controller import iOSDeviceController


@dataclass(frozen=True)
class ControllerHandle:
    controller: iOSDeviceController
    sim_udid: str


async def build_controller() -> ControllerHandle:
    sim_udid = os.environ.get("SIM_UDID")
    if not sim_udid:
        raise RuntimeError("SIM_UDID env var is required")
    width = int(os.environ.get("SIM_WIDTH", "402"))
    height = int(os.environ.get("SIM_HEIGHT", "874"))

    idb = IdbClientWrapper(udid=sim_udid)
    await idb.connect()

    controller = iOSDeviceController(
        ios_client=idb,
        device_id=sim_udid,
        device_width=width,
        device_height=height,
    )
    return ControllerHandle(controller=controller, sim_udid=sim_udid)
```

- [ ] **Step 2: Commit**

```bash
git add bridge/wda_proxy/controller_bootstrap.py
git commit -m "feat(wda_proxy): controller bootstrap from env"
```

### Task 1.8: FastAPI app + routes — TDD with mocked controller

**Files:**
- Create: `bridge/tests/wda_proxy/test_app_unit.py`
- Create: `bridge/wda_proxy/app.py`

- [ ] **Step 1: Write failing test using a fake controller**

`bridge/tests/wda_proxy/test_app_unit.py`:
```python
import base64
from unittest.mock import AsyncMock
import pytest
from fastapi.testclient import TestClient

from bridge.wda_proxy.app import create_app


@pytest.fixture
def mock_controller():
    m = AsyncMock()
    m.take_screenshot = AsyncMock(return_value=(b"\x89PNG\r\n", 402, 874, 3.0))
    m.get_ui_hierarchy = AsyncMock(return_value={"root": {"children": []}})
    m.get_foreground_bundle_id = AsyncMock(return_value="com.apple.springboard")
    m.tap = AsyncMock(return_value=None)
    m.tap_by_accessibility_id = AsyncMock(return_value=None)
    m.swipe = AsyncMock(return_value=None)
    m.input_text = AsyncMock(return_value=None)
    m.press_key = AsyncMock(return_value=None)
    m.launch_app = AsyncMock(return_value=None)
    return m


@pytest.fixture
def client(monkeypatch, mock_controller):
    monkeypatch.setenv("PROXY_TOKEN", "test-token")
    app = create_app(controller=mock_controller, sim_udid="ABC-123")
    c = TestClient(app)
    c.headers.update({"Authorization": "Bearer test-token"})
    return c


def test_healthz_no_auth_required(monkeypatch, mock_controller):
    monkeypatch.setenv("PROXY_TOKEN", "test-token")
    app = create_app(controller=mock_controller, sim_udid="ABC-123")
    c = TestClient(app)
    r = c.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "sim_udid": "ABC-123"}


def test_screenshot_returns_b64(client, mock_controller):
    r = client.post("/screenshot")
    assert r.status_code == 200
    body = r.json()
    assert base64.b64decode(body["png_b64"]) == b"\x89PNG\r\n"
    assert body["width"] == 402
    assert body["height"] == 874
    assert body["scale"] == 3.0
    mock_controller.take_screenshot.assert_awaited_once()


def test_tap_routes_to_controller(client, mock_controller):
    r = client.post("/action/tap", json={"x": 100, "y": 200})
    assert r.status_code == 200
    assert r.json()["ok"] is True
    mock_controller.tap.assert_awaited_once()
    call_kwargs = mock_controller.tap.await_args.kwargs or {}
    # Accept either keyword or positional — we verified by shape
    assert any(v == 100 for v in mock_controller.tap.await_args.args or []) or \
           call_kwargs.get("x") == 100 or \
           hasattr(mock_controller.tap.await_args.args[0], "x")


def test_tap_rejects_negative(client):
    r = client.post("/action/tap", json={"x": -1, "y": 0})
    assert r.status_code == 422


def test_tap_by_id_routes(client, mock_controller):
    r = client.post("/action/tap_by_id", json={"accessibility_id": "search_btn"})
    assert r.status_code == 200
    mock_controller.tap_by_accessibility_id.assert_awaited_once_with(
        accessibility_id="search_btn"
    )


def test_swipe_routes(client, mock_controller):
    r = client.post(
        "/action/swipe",
        json={"x1": 0, "y1": 0, "x2": 100, "y2": 100, "duration_ms": 300},
    )
    assert r.status_code == 200
    mock_controller.swipe.assert_awaited_once()


def test_type_routes(client, mock_controller):
    r = client.post("/action/type", json={"text": "hello"})
    assert r.status_code == 200
    mock_controller.input_text.assert_awaited_once_with(text="hello")


def test_key_routes(client, mock_controller):
    r = client.post("/action/key", json={"which": "home"})
    assert r.status_code == 200
    mock_controller.press_key.assert_awaited_once()


def test_launch_routes(client, mock_controller):
    r = client.post("/action/launch", json={"bundle_id": "com.apple.Calculator"})
    assert r.status_code == 200
    mock_controller.launch_app.assert_awaited_once_with(
        bundle_id="com.apple.Calculator"
    )


def test_wait_blocks_expected_time(client):
    import time
    t0 = time.monotonic()
    r = client.post("/action/wait", json={"ms": 150})
    elapsed_ms = (time.monotonic() - t0) * 1000
    assert r.status_code == 200
    assert 140 <= elapsed_ms <= 400  # generous upper bound


def test_state_returns_bundle(client):
    r = client.get("/state")
    assert r.status_code == 200
    body = r.json()
    assert body["bundle_id"] == "com.apple.springboard"
    assert body["sim_id"] == "ABC-123"


def test_ui_tree_returns_json(client):
    r = client.get("/ui_tree")
    assert r.status_code == 200
    assert r.json()["accessibility_json"] == {"root": {"children": []}}


def test_auth_required_on_action(monkeypatch, mock_controller):
    monkeypatch.setenv("PROXY_TOKEN", "test-token")
    app = create_app(controller=mock_controller, sim_udid="ABC-123")
    c = TestClient(app)
    r = c.post("/action/tap", json={"x": 1, "y": 1})
    assert r.status_code == 401
```

- [ ] **Step 2: Run — expect fail**

Run: `uv run pytest bridge/tests/wda_proxy/test_app_unit.py -v`
Expected: ImportError (no `create_app`).

- [ ] **Step 3: Implement `app.py`**

`bridge/wda_proxy/app.py`:
```python
"""FastAPI app exposing mobile-use iOS controller as REST."""

import asyncio
import base64
import logging
from typing import Any

from fastapi import Depends, FastAPI, HTTPException

from minitap.mobile_use.controllers.ios_controller import iOSDeviceController
from minitap.mobile_use.controllers.types import CoordinatesSelectorRequest

from .auth import require_bearer
from .logging import add_trace_id_middleware, configure_root_logging
from .models import (
    ActionResp, KeyReq, LaunchReq, ScreenshotResp, StateResp, SwipeReq,
    TapByIdReq, TapReq, TypeReq, UITreeResp, WaitReq,
)

log = logging.getLogger("wda_proxy")


def create_app(
    controller: iOSDeviceController,
    sim_udid: str,
) -> FastAPI:
    configure_root_logging()
    app = FastAPI(title="wda_proxy", version="0.1.0")
    add_trace_id_middleware(app)

    auth = [Depends(require_bearer)]

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {"ok": True, "sim_udid": sim_udid}

    @app.post("/screenshot", response_model=ScreenshotResp, dependencies=auth)
    async def screenshot() -> ScreenshotResp:
        png, w, h, scale = await controller.take_screenshot()
        return ScreenshotResp(
            png_b64=base64.b64encode(png).decode(),
            width=w,
            height=h,
            scale=scale,
        )

    @app.get("/ui_tree", response_model=UITreeResp, dependencies=auth)
    async def ui_tree() -> UITreeResp:
        tree = await controller.get_ui_hierarchy()
        return UITreeResp(accessibility_json=tree)

    @app.get("/state", response_model=StateResp, dependencies=auth)
    async def state() -> StateResp:
        bundle = await controller.get_foreground_bundle_id()
        return StateResp(
            bundle_id=bundle,
            device_info={
                "width": controller.device_width,
                "height": controller.device_height,
            },
            sim_id=sim_udid,
        )

    @app.post("/action/tap", response_model=ActionResp, dependencies=auth)
    async def tap(req: TapReq) -> ActionResp:
        await controller.tap(
            coords=CoordinatesSelectorRequest(x=int(req.x), y=int(req.y)),
        )
        return ActionResp(ok=True)

    @app.post("/action/tap_by_id", response_model=ActionResp, dependencies=auth)
    async def tap_by_id(req: TapByIdReq) -> ActionResp:
        await controller.tap_by_accessibility_id(accessibility_id=req.accessibility_id)
        return ActionResp(ok=True)

    @app.post("/action/swipe", response_model=ActionResp, dependencies=auth)
    async def swipe(req: SwipeReq) -> ActionResp:
        await controller.swipe(
            start=CoordinatesSelectorRequest(x=int(req.x1), y=int(req.y1)),
            end=CoordinatesSelectorRequest(x=int(req.x2), y=int(req.y2)),
            duration=req.duration_ms,
        )
        return ActionResp(ok=True)

    @app.post("/action/type", response_model=ActionResp, dependencies=auth)
    async def type_(req: TypeReq) -> ActionResp:
        await controller.input_text(text=req.text)
        return ActionResp(ok=True)

    @app.post("/action/key", response_model=ActionResp, dependencies=auth)
    async def key(req: KeyReq) -> ActionResp:
        await controller.press_key(which=req.which)
        return ActionResp(ok=True)

    @app.post("/action/launch", response_model=ActionResp, dependencies=auth)
    async def launch(req: LaunchReq) -> ActionResp:
        await controller.launch_app(bundle_id=req.bundle_id)
        return ActionResp(ok=True)

    @app.post("/action/wait", response_model=ActionResp, dependencies=auth)
    async def wait(req: WaitReq) -> ActionResp:
        await asyncio.sleep(req.ms / 1000.0)
        return ActionResp(ok=True)

    return app
```

> Note: `iOSDeviceController` method names for `tap_by_accessibility_id`, `press_key`, `input_text`, `launch_app`, `get_ui_hierarchy`, `take_screenshot`, `get_foreground_bundle_id` should be verified against the current class definition. If names differ, adjust the adapter calls in this single file — the schema + routes stay. Search:
> `grep -n "def " /Users/xiao/Downloads/Wooly/mobile-use/minitap/mobile_use/controllers/ios_controller.py`
> If any method doesn't exist on the controller but exists as a standalone tool under `minitap/mobile_use/tools/mobile/*.py`, import and call that tool with the controller as argument instead.

- [ ] **Step 4: Verify mobile-use method names**

Run:
```bash
grep -n "def " /Users/xiao/Downloads/Wooly/mobile-use/minitap/mobile_use/controllers/ios_controller.py | head -50
grep -rn "def execute" /Users/xiao/Downloads/Wooly/mobile-use/minitap/mobile_use/tools/mobile/ | head -20
```

- [ ] **Step 5: Reconcile `app.py` adapter lines with actual method names; run tests**

Run: `uv run pytest bridge/tests/wda_proxy/test_app_unit.py -v`
Expected: all tests PASS. If any fail with `AttributeError` on the mock, adjust the adapter line and matching `.assert_awaited_once_*` in the test.

- [ ] **Step 6: Commit**

```bash
git add bridge/wda_proxy/app.py bridge/tests/wda_proxy/test_app_unit.py
git commit -m "feat(wda_proxy): FastAPI routes over iOS controller"
```

### Task 1.9: Bonjour advertiser — TDD with real zeroconf loopback

**Files:**
- Create: `bridge/tests/wda_proxy/test_bonjour.py`
- Create: `bridge/wda_proxy/bonjour.py`

- [ ] **Step 1: Write failing test**

`bridge/tests/wda_proxy/test_bonjour.py`:
```python
import socket
import time
import pytest
from zeroconf import ServiceBrowser, Zeroconf

from bridge.wda_proxy.bonjour import BonjourAdvertiser


class _Collector:
    def __init__(self):
        self.found: list[str] = []

    def add_service(self, zc, type_, name):
        self.found.append(name)

    def remove_service(self, *a, **kw): pass
    def update_service(self, *a, **kw): pass


@pytest.mark.timeout(10)
def test_advertiser_registers_and_unregisters():
    ad = BonjourAdvertiser(
        service_name="test-wda",
        port=8788,
        ip=socket.gethostbyname(socket.gethostname()),
    )
    ad.start()
    try:
        zc = Zeroconf()
        col = _Collector()
        ServiceBrowser(zc, "_mobile-use._tcp.local.", col)
        # Give mDNS time to propagate on loopback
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

- [ ] **Step 2: Run — expect fail**

Run: `uv run pytest bridge/tests/wda_proxy/test_bonjour.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `bonjour.py`**

`bridge/wda_proxy/bonjour.py`:
```python
"""Bonjour/mDNS advertiser for the WDA proxy."""

import socket
from dataclasses import dataclass

from zeroconf import ServiceInfo, Zeroconf

SERVICE_TYPE = "_mobile-use._tcp.local."


@dataclass
class BonjourAdvertiser:
    service_name: str
    port: int
    ip: str

    def __post_init__(self):
        self._zc: Zeroconf | None = None
        self._info: ServiceInfo | None = None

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

Run: `uv run pytest bridge/tests/wda_proxy/test_bonjour.py -v`
Expected: PASS. (If it flakes on some CI hosts with broken multicast loopback, mark the test `@pytest.mark.bonjour` and keep it local-only.)

- [ ] **Step 5: Commit**

```bash
git add bridge/wda_proxy/bonjour.py bridge/tests/wda_proxy/test_bonjour.py
git commit -m "feat(wda_proxy): bonjour advertiser for _mobile-use._tcp"
```

### Task 1.10: `main.py` entrypoint

**Files:**
- Create: `bridge/wda_proxy/main.py`

- [ ] **Step 1: Implement `main.py`**

`bridge/wda_proxy/main.py`:
```python
"""Uvicorn entrypoint: python -m bridge.wda_proxy"""

import asyncio
import os
import socket
import sys

import uvicorn

from .app import create_app
from .bonjour import BonjourAdvertiser
from .controller_bootstrap import build_controller


def _local_ip() -> str:
    # Pick the outward-facing LAN IP, not 127.0.0.1
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


async def _amain() -> None:
    handle = await build_controller()
    app = create_app(controller=handle.controller, sim_udid=handle.sim_udid)
    port = int(os.environ.get("PROXY_PORT", "8788"))
    service_name = os.environ.get(
        "PROXY_SERVICE_NAME",
        f"wda-{socket.gethostname().split('.')[0]}",
    )
    ad = BonjourAdvertiser(service_name=service_name, port=port, ip=_local_ip())
    ad.start()
    try:
        config = uvicorn.Config(app, host="0.0.0.0", port=port, log_config=None)
        server = uvicorn.Server(config)
        await server.serve()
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

- [ ] **Step 2: Add `__main__.py` for `python -m bridge.wda_proxy` convenience**

`bridge/wda_proxy/__main__.py`:
```python
from .main import main

if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Smoke-run locally**

```bash
export PROXY_TOKEN=$(openssl rand -hex 32)
export SIM_UDID=$(xcrun simctl list devices booted | awk -F'[()]' '/iPhone 17 Pro/ {print $2; exit}')
uv run python -m bridge.wda_proxy &
PID=$!
sleep 2
curl -s http://127.0.0.1:8788/healthz
curl -s -H "Authorization: Bearer $PROXY_TOKEN" -X POST http://127.0.0.1:8788/screenshot | jq '.width, .height'
kill $PID
```
Expected:
- `/healthz` returns `{"ok": true, "sim_udid": "..."}`.
- `/screenshot` returns `png_b64`, `width`, `height`.

- [ ] **Step 4: Commit**

```bash
git add bridge/wda_proxy/main.py bridge/wda_proxy/__main__.py
git commit -m "feat(wda_proxy): main entrypoint with bonjour + uvicorn"
```

### Task 1.11: Integration test gated by simulator

**Files:**
- Create: `bridge/tests/wda_proxy/test_integration.py`

- [ ] **Step 1: Add `simulator` marker to `pyproject.toml`**

Under `[tool.pytest.ini_options]`:
```toml
[tool.pytest.ini_options]
markers = [
  "simulator: requires a booted iPhone 17 Pro simulator (gated by SIM_UDID env)",
]
asyncio_mode = "auto"
```

- [ ] **Step 2: Write integration test**

`bridge/tests/wda_proxy/test_integration.py`:
```python
import asyncio
import base64
import os
import pytest
import httpx

from bridge.wda_proxy.app import create_app
from bridge.wda_proxy.controller_bootstrap import build_controller


pytestmark = [pytest.mark.simulator]


@pytest.fixture
def has_sim():
    if not os.environ.get("SIM_UDID"):
        pytest.skip("SIM_UDID not set")


@pytest.fixture
async def client(monkeypatch, has_sim):
    monkeypatch.setenv("PROXY_TOKEN", "test-token")
    handle = await build_controller()
    app = create_app(controller=handle.controller, sim_udid=handle.sim_udid)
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
    assert r.json()["bundle_id"]  # non-null


async def test_launch_calculator_then_check_bundle(client):
    r = await client.post(
        "/action/launch", json={"bundle_id": "com.apple.calculator"}
    )
    assert r.status_code == 200
    await asyncio.sleep(1.5)
    r2 = await client.get("/state")
    assert "calculator" in r2.json()["bundle_id"].lower()
```

- [ ] **Step 3: Run integration tests**

Run:
```bash
export SIM_UDID=$(xcrun simctl list devices booted | awk -F'[()]' '/iPhone 17 Pro/ {print $2; exit}')
uv run pytest -m simulator bridge/tests/wda_proxy/test_integration.py -v
```
Expected: all PASS against the booted simulator.

- [ ] **Step 4: Commit**

```bash
git add bridge/tests/wda_proxy/test_integration.py pyproject.toml
git commit -m "test(wda_proxy): integration tests against booted simulator"
```

### Task 1.12: README + end-of-chunk consolidation

**Files:**
- Create / replace: `bridge/wda_proxy/README.md`

- [ ] **Step 1: Write README**

`bridge/wda_proxy/README.md`:
```markdown
# wda_proxy

Thin FastAPI service that exposes `minitap.mobile_use.controllers.ios_controller.iOSDeviceController` as REST over LAN, advertised via Bonjour. Driven by the iPhone-side Cactus agent.

## Run

```bash
export PROXY_TOKEN=$(openssl rand -hex 32)
export SIM_UDID=$(xcrun simctl list devices booted | awk -F'[()]' '/iPhone 17 Pro/ {print $2; exit}')
uv run python -m bridge.wda_proxy
```

Service listens on `:8788`. Bonjour name defaults to `wda-<host>.local.` under `_mobile-use._tcp.local.`.

## REST surface

- `GET  /healthz`
- `POST /screenshot`
- `GET  /ui_tree`
- `GET  /state`
- `POST /action/tap` `{x, y}`
- `POST /action/tap_by_id` `{accessibility_id}`
- `POST /action/swipe` `{x1,y1,x2,y2,duration_ms}`
- `POST /action/type` `{text}`
- `POST /action/key` `{which: home|back|enter|escape|volume_up|volume_down}`
- `POST /action/launch` `{bundle_id}`
- `POST /action/wait` `{ms}`

All routes except `/healthz` require `Authorization: Bearer $PROXY_TOKEN`.

## Tests

Unit (mocked):
```bash
uv run pytest bridge/tests/wda_proxy -v -m "not simulator"
```

Integration (requires a booted sim):
```bash
export SIM_UDID=$(xcrun simctl list devices booted | awk -F'[()]' '/iPhone 17 Pro/ {print $2; exit}')
uv run pytest -m simulator bridge/tests/wda_proxy -v
```
```

- [ ] **Step 2: Run the full chunk-1 test suite**

```bash
uv run pytest bridge/tests/wda_proxy -v -m "not simulator"
```
Expected: all unit tests PASS (models / auth / logging / app / bonjour).

- [ ] **Step 3: Commit**

```bash
git add bridge/wda_proxy/README.md
git commit -m "docs(wda_proxy): README with run + test instructions"
```

### Chunk 1 Exit Criteria

- [ ] Package importable: `python -c "from bridge.wda_proxy.app import create_app"`
- [ ] Unit tests pass: `uv run pytest bridge/tests/wda_proxy -v -m "not simulator"`
- [ ] Integration tests pass against a booted iPhone 17 Pro simulator.
- [ ] `curl /healthz` returns 200 after `python -m bridge.wda_proxy`.
- [ ] Bonjour advertiser visible via `dns-sd -B _mobile-use._tcp` on macOS.
- [ ] README includes run + test instructions.

---

## Chunk 2: iPhone app skeleton (SwiftUI + pairing + MacProxyClient)

**Goal of this chunk:** An iOS Xcode project with SwiftUI shell, pairing flow (QR scan → Keychain), Bonjour discovery of Mac proxy, and a typed `MacProxyClient` that can hit every route from Chunk 1. A debug view in the app lets you fire individual actions by hand and see screenshots. No Cactus, no voice capture yet.

**Files:**
- Create: `ios-app/CactusRouter.xcodeproj/` — Xcode project (generated; leaf files listed below)
- Create: `ios-app/CactusRouter/CactusRouterApp.swift` — `@main` SwiftUI entry
- Create: `ios-app/CactusRouter/Views/RootView.swift`
- Create: `ios-app/CactusRouter/Views/PairingView.swift`
- Create: `ios-app/CactusRouter/Views/HomeView.swift`
- Create: `ios-app/CactusRouter/Views/DebugView.swift` — manual action buttons + screenshot preview
- Create: `ios-app/CactusRouter/Views/SettingsView.swift` — config-file editor
- Create: `ios-app/CactusRouter/Networking/MacProxyClient.swift`
- Create: `ios-app/CactusRouter/Networking/MacProxyTypes.swift` — request/response structs
- Create: `ios-app/CactusRouter/Networking/BonjourDiscovery.swift`
- Create: `ios-app/CactusRouter/Security/KeychainStore.swift`
- Create: `ios-app/CactusRouter/Config/AppConfig.swift` — reads `Documents/config.env`
- Create: `ios-app/CactusRouter/Util/QRScanner.swift` — AVFoundation scanner
- Create: `ios-app/CactusRouter/Resources/Config.plist` — build-time defaults
- Create: `ios-app/CactusRouter/Resources/Info.plist` — usage descriptions
- Create: `ios-app/CactusRouterTests/MacProxyClientTests.swift`
- Create: `ios-app/CactusRouterTests/MacProxyTypesTests.swift`
- Create: `ios-app/CactusRouterTests/BonjourDiscoveryTests.swift`
- Create: `ios-app/CactusRouterTests/KeychainStoreTests.swift`
- Create: `ios-app/CactusRouterTests/AppConfigTests.swift`
- Create: `ios-app/Package.swift` — SPM config (ZIPFoundation for Chunk 3, declared now so later chunks don't touch the project structure)
- Create: `ios-app/.gitignore`
- Create: `ios-app/README.md`

### Task 2.1: Xcode project skeleton

**Files:** generated by Xcode + a handful of committed source files

- [ ] **Step 1: Create the project via Xcode**

From Xcode 16+: `File → New → Project → iOS App`
- Product Name: `CactusRouter`
- Organization identifier: `info.orcanet`
- Interface: SwiftUI
- Language: Swift
- Storage: None
- Include Tests: YES
- Location: `/Users/xiao/Downloads/Wooly/ios-app/`

- [ ] **Step 2: Under project settings**

- Deployment target: iOS 17.0
- Supported device: iPhone only, Portrait only
- Info.plist usage strings (add via "Custom iOS Target Properties"):
  - `NSMicrophoneUsageDescription`: "Record voice commands for the agent."
  - `NSCameraUsageDescription`: "Scan Mac pairing QR code."
  - `NSLocalNetworkUsageDescription`: "Discover your Mac on the local network."
  - `NSBonjourServices`: `[_mobile-use._tcp]`
- Capabilities: Keychain Sharing — off. Background Modes — off.

- [ ] **Step 3: Commit skeleton**

```bash
git add ios-app
git commit -m "chore(ios): xcode project skeleton"
```

### Task 2.2: `AppConfig.swift` (TDD)

**Files:**
- Create: `ios-app/CactusRouter/Config/AppConfig.swift`
- Create: `ios-app/CactusRouter/Resources/Config.plist`
- Create: `ios-app/CactusRouterTests/AppConfigTests.swift`

- [ ] **Step 1: Write failing tests**

`ios-app/CactusRouterTests/AppConfigTests.swift`:
```swift
import XCTest
@testable import CactusRouter

final class AppConfigTests: XCTestCase {
    func testDefaultsWhenFileMissing() throws {
        let cfg = try AppConfig.load(envFileURL: URL(fileURLWithPath: "/tmp/does-not-exist-\(UUID().uuidString)"))
        XCTAssertEqual(cfg.maxRecordingSeconds, 30)
        XCTAssertEqual(cfg.historyMaxTurns, 6)
        XCTAssertEqual(cfg.screenshotMaxDim, 768)
        XCTAssertEqual(cfg.agentModel, "google/gemma-4-E2B-it")
    }

    func testOverridesFromEnvFile() throws {
        let tmp = FileManager.default.temporaryDirectory
            .appendingPathComponent("cfg-\(UUID().uuidString).env")
        try """
        MAX_RECORDING_SECONDS=15
        HISTORY_MAX_TURNS=10
        SCREENSHOT_MAX_DIM=512
        # a comment
        AGENT_MODEL=google/gemma-4-E4B-it
        """.write(to: tmp, atomically: true, encoding: .utf8)

        let cfg = try AppConfig.load(envFileURL: tmp)
        XCTAssertEqual(cfg.maxRecordingSeconds, 15)
        XCTAssertEqual(cfg.historyMaxTurns, 10)
        XCTAssertEqual(cfg.screenshotMaxDim, 512)
        XCTAssertEqual(cfg.agentModel, "google/gemma-4-E4B-it")
    }

    func testBoolParsing() throws {
        let tmp = FileManager.default.temporaryDirectory
            .appendingPathComponent("cfg-\(UUID().uuidString).env")
        try "USE_SILERO_VAD=true\nINCLUDE_SCREENSHOT=false".write(to: tmp, atomically: true, encoding: .utf8)
        let cfg = try AppConfig.load(envFileURL: tmp)
        XCTAssertTrue(cfg.useSileroVAD)
        XCTAssertFalse(cfg.includeScreenshot)
    }

    func testInvalidValueRejected() throws {
        let tmp = FileManager.default.temporaryDirectory
            .appendingPathComponent("cfg-\(UUID().uuidString).env")
        try "MAX_RECORDING_SECONDS=-1".write(to: tmp, atomically: true, encoding: .utf8)
        XCTAssertThrowsError(try AppConfig.load(envFileURL: tmp))
    }
}
```

- [ ] **Step 2: Run — expect build failure (missing type)**

Run: `xcodebuild -project ios-app/CactusRouter.xcodeproj -scheme CactusRouter -destination 'platform=iOS Simulator,name=iPhone 17 Pro' test`
Expected: compile error.

- [ ] **Step 3: Implement `AppConfig.swift`**

`ios-app/CactusRouter/Config/AppConfig.swift`:
```swift
import Foundation

public struct AppConfig: Equatable {
    // Models
    public var agentModel: String
    public var whisperModel: String

    // Audio
    public var maxRecordingSeconds: Int
    public var silenceAutoStopMs: Int
    public var minRecordingMs: Int
    public var useSileroVAD: Bool
    public var vadRmsThreshold: Double

    // History
    public var maxSteps: Int
    public var historyMaxTurns: Int
    public var historyMaxTokens: Int
    public var historyKeepFirst: Int
    public var historyKeepLast: Int
    public var historyDropImagesAfter: Int

    // Generation
    public var temperature: Double
    public var topP: Double
    public var maxOutputTokens: Int

    // Perception
    public var screenshotMaxDim: Int
    public var includeUITree: Bool
    public var includeScreenshot: Bool

    // Runtime
    public var residency: String
    public var agentDeadlineSeconds: Int

    public static let defaults = AppConfig(
        agentModel: "google/gemma-4-E2B-it",
        whisperModel: "openai/whisper-small",
        maxRecordingSeconds: 30,
        silenceAutoStopMs: 800,
        minRecordingMs: 300,
        useSileroVAD: false,
        vadRmsThreshold: 0.015,
        maxSteps: 30,
        historyMaxTurns: 6,
        historyMaxTokens: 2500,
        historyKeepFirst: 2,
        historyKeepLast: 3,
        historyDropImagesAfter: 2,
        temperature: 0.2,
        topP: 0.9,
        maxOutputTokens: 512,
        screenshotMaxDim: 768,
        includeUITree: true,
        includeScreenshot: true,
        residency: "both",
        agentDeadlineSeconds: 90
    )

    public enum LoadError: Error { case invalid(key: String, reason: String) }

    public static func load(envFileURL: URL) throws -> AppConfig {
        var cfg = AppConfig.defaults
        guard let data = try? Data(contentsOf: envFileURL),
              let text = String(data: data, encoding: .utf8)
        else { return cfg }

        for raw in text.split(separator: "\n") {
            let line = raw.trimmingCharacters(in: .whitespaces)
            if line.isEmpty || line.hasPrefix("#") { continue }
            let parts = line.split(separator: "=", maxSplits: 1).map { String($0) }
            guard parts.count == 2 else { continue }
            let k = parts[0].trimmingCharacters(in: .whitespaces)
            let v = parts[1].trimmingCharacters(in: .whitespaces)
            try cfg.apply(key: k, value: v)
        }
        return cfg
    }

    mutating func apply(key: String, value: String) throws {
        func int(_ s: String, min: Int = Int.min, max: Int = Int.max) throws -> Int {
            guard let i = Int(s), i >= min, i <= max else {
                throw LoadError.invalid(key: key, reason: "int out of range")
            }
            return i
        }
        func dbl(_ s: String) throws -> Double {
            guard let d = Double(s) else {
                throw LoadError.invalid(key: key, reason: "not a double")
            }
            return d
        }
        func bool(_ s: String) -> Bool { ["true","1","yes","on"].contains(s.lowercased()) }

        switch key {
        case "AGENT_MODEL":                 agentModel = value
        case "WHISPER_MODEL":               whisperModel = value
        case "MAX_RECORDING_SECONDS":       maxRecordingSeconds = try int(value, min: 1, max: 120)
        case "SILENCE_AUTO_STOP_MS":        silenceAutoStopMs = try int(value, min: 0, max: 10_000)
        case "MIN_RECORDING_MS":            minRecordingMs = try int(value, min: 0, max: 10_000)
        case "USE_SILERO_VAD":              useSileroVAD = bool(value)
        case "VAD_RMS_THRESHOLD":           vadRmsThreshold = try dbl(value)
        case "MAX_STEPS":                   maxSteps = try int(value, min: 1, max: 200)
        case "HISTORY_MAX_TURNS":           historyMaxTurns = try int(value, min: 2, max: 100)
        case "HISTORY_MAX_TOKENS":          historyMaxTokens = try int(value, min: 500, max: 32_000)
        case "HISTORY_KEEP_FIRST":          historyKeepFirst = try int(value, min: 0, max: 10)
        case "HISTORY_KEEP_LAST":           historyKeepLast = try int(value, min: 0, max: 10)
        case "HISTORY_DROP_IMAGES_AFTER":   historyDropImagesAfter = try int(value, min: 0, max: 50)
        case "TEMPERATURE":                 temperature = try dbl(value)
        case "TOP_P":                       topP = try dbl(value)
        case "MAX_OUTPUT_TOKENS":           maxOutputTokens = try int(value, min: 16, max: 4096)
        case "SCREENSHOT_MAX_DIM":          screenshotMaxDim = try int(value, min: 128, max: 4096)
        case "INCLUDE_UI_TREE":             includeUITree = bool(value)
        case "INCLUDE_SCREENSHOT":          includeScreenshot = bool(value)
        case "RESIDENCY":                   residency = value
        case "AGENT_DEADLINE_SECONDS":      agentDeadlineSeconds = try int(value, min: 10, max: 600)
        default:
            return  // unknown keys ignored (forward-compat)
        }
    }
}
```

- [ ] **Step 4: Run — expect pass**

Run: `xcodebuild ... test` (same as above)
Expected: `AppConfigTests` PASSES (4 tests).

- [ ] **Step 5: Commit**

```bash
git add ios-app/CactusRouter/Config ios-app/CactusRouterTests/AppConfigTests.swift
git commit -m "feat(ios): AppConfig with Documents/config.env override"
```

### Task 2.3: `KeychainStore.swift` (TDD)

**Files:**
- Create: `ios-app/CactusRouter/Security/KeychainStore.swift`
- Create: `ios-app/CactusRouterTests/KeychainStoreTests.swift`

- [ ] **Step 1: Write failing tests**

`ios-app/CactusRouterTests/KeychainStoreTests.swift`:
```swift
import XCTest
@testable import CactusRouter

final class KeychainStoreTests: XCTestCase {
    var store: KeychainStore!

    override func setUp() {
        super.setUp()
        // namespace per-test to prevent bleed
        store = KeychainStore(service: "test.\(UUID().uuidString)")
    }

    override func tearDown() {
        try? store.removeAll()
        super.tearDown()
    }

    func testRoundTrip() throws {
        try store.set("proxy_token", value: "abc")
        XCTAssertEqual(try store.get("proxy_token"), "abc")
    }

    func testMissingReturnsNil() throws {
        XCTAssertNil(try store.get("nope"))
    }

    func testOverwrite() throws {
        try store.set("k", value: "v1")
        try store.set("k", value: "v2")
        XCTAssertEqual(try store.get("k"), "v2")
    }

    func testDelete() throws {
        try store.set("k", value: "v")
        try store.delete("k")
        XCTAssertNil(try store.get("k"))
    }
}
```

- [ ] **Step 2: Run — expect compile error**

- [ ] **Step 3: Implement `KeychainStore.swift`**

`ios-app/CactusRouter/Security/KeychainStore.swift`:
```swift
import Foundation
import Security

public struct KeychainStore {
    public let service: String

    public enum Err: Error { case osstatus(OSStatus) }

    public init(service: String) { self.service = service }

    public func set(_ account: String, value: String) throws {
        let data = Data(value.utf8)
        var q: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        SecItemDelete(q as CFDictionary)
        q[kSecValueData as String] = data
        q[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        let status = SecItemAdd(q as CFDictionary, nil)
        if status != errSecSuccess { throw Err.osstatus(status) }
    }

    public func get(_ account: String) throws -> String? {
        let q: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var out: CFTypeRef?
        let status = SecItemCopyMatching(q as CFDictionary, &out)
        if status == errSecItemNotFound { return nil }
        if status != errSecSuccess { throw Err.osstatus(status) }
        guard let d = out as? Data, let s = String(data: d, encoding: .utf8)
        else { return nil }
        return s
    }

    public func delete(_ account: String) throws {
        let q: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        let status = SecItemDelete(q as CFDictionary)
        if status != errSecSuccess && status != errSecItemNotFound {
            throw Err.osstatus(status)
        }
    }

    public func removeAll() throws {
        let q: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
        ]
        let status = SecItemDelete(q as CFDictionary)
        if status != errSecSuccess && status != errSecItemNotFound {
            throw Err.osstatus(status)
        }
    }
}
```

- [ ] **Step 4: Run tests — expect pass**

- [ ] **Step 5: Commit**

```bash
git add ios-app/CactusRouter/Security ios-app/CactusRouterTests/KeychainStoreTests.swift
git commit -m "feat(ios): KeychainStore for proxy token + URL"
```

### Task 2.4: `MacProxyTypes.swift` (TDD — request/response mirroring Chunk 1 schema)

**Files:**
- Create: `ios-app/CactusRouter/Networking/MacProxyTypes.swift`
- Create: `ios-app/CactusRouterTests/MacProxyTypesTests.swift`

- [ ] **Step 1: Write failing tests for encode/decode**

`ios-app/CactusRouterTests/MacProxyTypesTests.swift`:
```swift
import XCTest
@testable import CactusRouter

final class MacProxyTypesTests: XCTestCase {
    func testTapEncodes() throws {
        let req = TapRequest(x: 10.5, y: 20)
        let data = try JSONEncoder().encode(req)
        let json = String(data: data, encoding: .utf8)!
        XCTAssertTrue(json.contains("\"x\":10.5"))
        XCTAssertTrue(json.contains("\"y\":20"))
    }

    func testScreenshotDecodes() throws {
        let data = """
        {"png_b64":"AAAA","width":402,"height":874,"scale":3.0}
        """.data(using: .utf8)!
        let resp = try JSONDecoder().decode(ScreenshotResponse.self, from: data)
        XCTAssertEqual(resp.width, 402)
        XCTAssertEqual(resp.height, 874)
        XCTAssertEqual(resp.scale, 3.0)
    }

    func testStateDecodesOptionalBundle() throws {
        let data = #"{"bundle_id":null,"device_info":{"width":402,"height":874},"sim_id":"X"}"#.data(using: .utf8)!
        let resp = try JSONDecoder().decode(StateResponse.self, from: data)
        XCTAssertNil(resp.bundleID)
        XCTAssertEqual(resp.simID, "X")
    }

    func testKeyEnumDecodes() throws {
        let data = #"{"which":"home"}"#.data(using: .utf8)!
        let r = try JSONDecoder().decode(KeyRequest.self, from: data)
        XCTAssertEqual(r.which, .home)
    }
}
```

- [ ] **Step 2: Implement `MacProxyTypes.swift`**

`ios-app/CactusRouter/Networking/MacProxyTypes.swift`:
```swift
import Foundation

public struct TapRequest: Codable, Equatable {
    public let x: Double
    public let y: Double
}
public struct TapByIdRequest: Codable, Equatable {
    public let accessibilityID: String
    enum CodingKeys: String, CodingKey { case accessibilityID = "accessibility_id" }
}
public struct SwipeRequest: Codable, Equatable {
    public let x1, y1, x2, y2: Double
    public let durationMs: Int
    enum CodingKeys: String, CodingKey {
        case x1, y1, x2, y2
        case durationMs = "duration_ms"
    }
}
public struct TypeRequest: Codable, Equatable { public let text: String }
public enum KeyName: String, Codable { case home, back, enter, escape, volume_up, volume_down }
public struct KeyRequest: Codable, Equatable { public let which: KeyName }
public struct LaunchRequest: Codable, Equatable {
    public let bundleID: String
    enum CodingKeys: String, CodingKey { case bundleID = "bundle_id" }
}
public struct WaitRequest: Codable, Equatable { public let ms: Int }

public struct ScreenshotResponse: Codable, Equatable {
    public let pngB64: String
    public let width: Int
    public let height: Int
    public let scale: Double
    enum CodingKeys: String, CodingKey {
        case pngB64 = "png_b64"
        case width, height, scale
    }
}
public struct UITreeResponse: Codable, Equatable {
    public let accessibilityJSON: JSONValue
    enum CodingKeys: String, CodingKey { case accessibilityJSON = "accessibility_json" }
}
public struct StateResponse: Codable, Equatable {
    public let bundleID: String?
    public let deviceInfo: JSONValue
    public let simID: String?
    enum CodingKeys: String, CodingKey {
        case bundleID = "bundle_id"
        case deviceInfo = "device_info"
        case simID = "sim_id"
    }
}
public struct ActionResponse: Codable, Equatable {
    public let ok: Bool
    public let detail: String?
}

/// Minimal untyped JSON value — lets us hold the UI tree without committing to a schema.
public enum JSONValue: Codable, Equatable {
    case null
    case bool(Bool)
    case number(Double)
    case string(String)
    case array([JSONValue])
    case object([String: JSONValue])

    public init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil()                      { self = .null; return }
        if let v = try? c.decode(Bool.self)   { self = .bool(v); return }
        if let v = try? c.decode(Double.self) { self = .number(v); return }
        if let v = try? c.decode(String.self) { self = .string(v); return }
        if let v = try? c.decode([JSONValue].self) { self = .array(v); return }
        if let v = try? c.decode([String: JSONValue].self) { self = .object(v); return }
        throw DecodingError.dataCorruptedError(
            in: c, debugDescription: "unrecognized JSON")
    }
    public func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .null:          try c.encodeNil()
        case .bool(let v):   try c.encode(v)
        case .number(let v): try c.encode(v)
        case .string(let v): try c.encode(v)
        case .array(let v):  try c.encode(v)
        case .object(let v): try c.encode(v)
        }
    }
}
```

- [ ] **Step 3: Run — expect pass**

- [ ] **Step 4: Commit**

```bash
git add ios-app/CactusRouter/Networking/MacProxyTypes.swift \
        ios-app/CactusRouterTests/MacProxyTypesTests.swift
git commit -m "feat(ios): MacProxy request/response types"
```

### Task 2.5: `MacProxyClient.swift` (TDD with URLProtocol stub)

**Files:**
- Create: `ios-app/CactusRouter/Networking/MacProxyClient.swift`
- Create: `ios-app/CactusRouterTests/MacProxyClientTests.swift`
- Create: `ios-app/CactusRouterTests/TestSupport/StubURLProtocol.swift`

- [ ] **Step 1: Add `StubURLProtocol.swift`**

`ios-app/CactusRouterTests/TestSupport/StubURLProtocol.swift`:
```swift
import Foundation

final class StubURLProtocol: URLProtocol {
    struct Response {
        let status: Int
        let body: Data
        let headers: [String: String]
    }
    nonisolated(unsafe) static var handler: ((URLRequest) -> Response)?

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        guard let h = Self.handler else { fatalError("no handler") }
        let req = request
        let resp = h(req)
        let url = req.url!
        let http = HTTPURLResponse(url: url, statusCode: resp.status,
                                   httpVersion: "HTTP/1.1", headerFields: resp.headers)!
        client?.urlProtocol(self, didReceive: http, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: resp.body)
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() { }
}
```

- [ ] **Step 2: Write failing tests**

`ios-app/CactusRouterTests/MacProxyClientTests.swift`:
```swift
import XCTest
@testable import CactusRouter

final class MacProxyClientTests: XCTestCase {
    var config: URLSessionConfiguration!
    var session: URLSession!
    var client: MacProxyClient!

    override func setUp() {
        super.setUp()
        config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [StubURLProtocol.self]
        session = URLSession(configuration: config)
        client = MacProxyClient(
            baseURL: URL(string: "http://mac.local:8788")!,
            token: "tok",
            session: session
        )
    }

    override func tearDown() {
        StubURLProtocol.handler = nil
        super.tearDown()
    }

    func testTapHitsCorrectRoute() async throws {
        var captured: URLRequest?
        StubURLProtocol.handler = { req in
            captured = req
            return .init(status: 200,
                         body: #"{"ok":true,"detail":null}"#.data(using: .utf8)!,
                         headers: ["Content-Type": "application/json"])
        }

        try await client.tap(x: 10, y: 20)

        XCTAssertEqual(captured?.url?.path, "/action/tap")
        XCTAssertEqual(captured?.httpMethod, "POST")
        XCTAssertEqual(captured?.value(forHTTPHeaderField: "Authorization"), "Bearer tok")
        XCTAssertNotNil(captured?.value(forHTTPHeaderField: "X-Trace-Id"))
        let body = try JSONSerialization.jsonObject(with: captured!.httpBody!) as! [String: Any]
        XCTAssertEqual(body["x"] as? Double, 10)
        XCTAssertEqual(body["y"] as? Double, 20)
    }

    func testScreenshotDecodes() async throws {
        StubURLProtocol.handler = { _ in
            .init(
                status: 200,
                body: #"{"png_b64":"AAAA","width":100,"height":200,"scale":2.0}"#.data(using: .utf8)!,
                headers: ["Content-Type": "application/json"]
            )
        }
        let shot = try await client.screenshot()
        XCTAssertEqual(shot.width, 100)
        XCTAssertEqual(shot.height, 200)
    }

    func testUnauthorizedThrowsMappedError() async {
        StubURLProtocol.handler = { _ in
            .init(status: 401, body: Data(),
                  headers: ["Content-Type": "application/json"])
        }
        do {
            _ = try await client.screenshot()
            XCTFail("expected throw")
        } catch MacProxyError.unauthorized {
            // ok
        } catch {
            XCTFail("wrong error: \(error)")
        }
    }

    func testTimeoutMapped() async {
        StubURLProtocol.handler = { _ in
            Thread.sleep(forTimeInterval: 2.5)
            return .init(status: 200, body: Data(), headers: [:])
        }
        let fastClient = MacProxyClient(
            baseURL: URL(string: "http://mac.local:8788")!,
            token: "tok",
            session: session,
            timeout: 0.2
        )
        do {
            _ = try await fastClient.screenshot()
            XCTFail("expected timeout")
        } catch MacProxyError.timeout {
            // ok
        } catch {
            XCTFail("wrong error: \(error)")
        }
    }
}
```

- [ ] **Step 3: Implement `MacProxyClient.swift`**

`ios-app/CactusRouter/Networking/MacProxyClient.swift`:
```swift
import Foundation

public enum MacProxyError: Error, Equatable {
    case unauthorized
    case simulatorDown
    case timeout
    case http(status: Int, body: String)
    case decode(String)
    case network(String)
}

public actor MacProxyClient {
    public let baseURL: URL
    public let token: String
    private let session: URLSession
    private let timeout: TimeInterval
    private let encoder: JSONEncoder
    private let decoder: JSONDecoder

    public init(
        baseURL: URL,
        token: String,
        session: URLSession = .shared,
        timeout: TimeInterval = 10
    ) {
        self.baseURL = baseURL
        self.token = token
        self.session = session
        self.timeout = timeout
        self.encoder = JSONEncoder()
        self.decoder = JSONDecoder()
    }

    // MARK: Public surface

    public func screenshot() async throws -> ScreenshotResponse {
        try await post(path: "/screenshot", body: EmptyBody(), as: ScreenshotResponse.self)
    }
    public func uiTree() async throws -> UITreeResponse {
        try await get(path: "/ui_tree", as: UITreeResponse.self)
    }
    public func state() async throws -> StateResponse {
        try await get(path: "/state", as: StateResponse.self)
    }
    public func tap(x: Double, y: Double) async throws {
        _ = try await post(
            path: "/action/tap",
            body: TapRequest(x: x, y: y),
            as: ActionResponse.self)
    }
    public func tapById(_ id: String) async throws {
        _ = try await post(
            path: "/action/tap_by_id",
            body: TapByIdRequest(accessibilityID: id),
            as: ActionResponse.self)
    }
    public func swipe(x1: Double, y1: Double, x2: Double, y2: Double, durationMs: Int = 400) async throws {
        _ = try await post(
            path: "/action/swipe",
            body: SwipeRequest(x1: x1, y1: y1, x2: x2, y2: y2, durationMs: durationMs),
            as: ActionResponse.self)
    }
    public func type(_ text: String) async throws {
        _ = try await post(path: "/action/type", body: TypeRequest(text: text), as: ActionResponse.self)
    }
    public func key(_ which: KeyName) async throws {
        _ = try await post(path: "/action/key", body: KeyRequest(which: which), as: ActionResponse.self)
    }
    public func launch(bundleID: String) async throws {
        _ = try await post(path: "/action/launch",
                           body: LaunchRequest(bundleID: bundleID),
                           as: ActionResponse.self)
    }
    public func wait(ms: Int) async throws {
        _ = try await post(path: "/action/wait", body: WaitRequest(ms: ms), as: ActionResponse.self)
    }
    public func healthz() async throws -> Bool {
        struct H: Codable { let ok: Bool }
        return try await get(path: "/healthz", as: H.self).ok
    }

    // MARK: Internals

    private struct EmptyBody: Codable {}

    private func get<R: Decodable>(path: String, as: R.Type) async throws -> R {
        try await send(path: path, method: "GET", body: nil as EmptyBody?, as: R.self)
    }
    private func post<B: Encodable, R: Decodable>(
        path: String, body: B, as: R.Type
    ) async throws -> R {
        try await send(path: path, method: "POST", body: body, as: R.self)
    }

    private func send<B: Encodable, R: Decodable>(
        path: String, method: String, body: B?, as: R.Type
    ) async throws -> R {
        var req = URLRequest(url: baseURL.appendingPathComponent(path))
        req.httpMethod = method
        req.timeoutInterval = timeout
        req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        req.setValue(UUID().uuidString, forHTTPHeaderField: "X-Trace-Id")
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let body {
            req.httpBody = try encoder.encode(body)
        }

        let (data, resp): (Data, URLResponse)
        do {
            (data, resp) = try await session.data(for: req)
        } catch {
            let ns = error as NSError
            if ns.domain == NSURLErrorDomain && ns.code == NSURLErrorTimedOut {
                throw MacProxyError.timeout
            }
            throw MacProxyError.network(error.localizedDescription)
        }
        guard let http = resp as? HTTPURLResponse else {
            throw MacProxyError.network("non-HTTP response")
        }
        switch http.statusCode {
        case 200:
            do { return try decoder.decode(R.self, from: data) }
            catch { throw MacProxyError.decode(String(describing: error)) }
        case 401:
            throw MacProxyError.unauthorized
        case 503:
            throw MacProxyError.simulatorDown
        default:
            throw MacProxyError.http(
                status: http.statusCode,
                body: String(data: data, encoding: .utf8) ?? "")
        }
    }
}
```

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add ios-app/CactusRouter/Networking/MacProxyClient.swift \
        ios-app/CactusRouterTests/MacProxyClientTests.swift \
        ios-app/CactusRouterTests/TestSupport/StubURLProtocol.swift
git commit -m "feat(ios): MacProxyClient with URLProtocol-stubbed tests"
```

### Task 2.6: `BonjourDiscovery.swift` (TDD via NetServiceBrowser mock)

**Files:**
- Create: `ios-app/CactusRouter/Networking/BonjourDiscovery.swift`
- Create: `ios-app/CactusRouterTests/BonjourDiscoveryTests.swift`

(For v1 we test the parser that turns a resolved `NetService` into a `MacProxyEndpoint`. End-to-end LAN discovery is verified in manual checklist since multicast loopback in XCTest is unreliable.)

- [ ] **Step 1: Write failing test**

`ios-app/CactusRouterTests/BonjourDiscoveryTests.swift`:
```swift
import XCTest
@testable import CactusRouter

final class BonjourDiscoveryTests: XCTestCase {
    func testEndpointParsingFromResolvedFields() throws {
        let ep = MacProxyEndpoint.fromResolved(
            serviceName: "wda-mymac",
            hostName: "mymac.local.",
            addresses: [ip("192.168.1.5")],
            port: 8788
        )
        XCTAssertEqual(ep?.baseURL.absoluteString, "http://192.168.1.5:8788")
        XCTAssertEqual(ep?.serviceName, "wda-mymac")
    }

    func testSkipsLinkLocalV6() throws {
        let ep = MacProxyEndpoint.fromResolved(
            serviceName: "wda", hostName: "x.local.",
            addresses: [linkLocalV6(), ip("10.0.0.5")],
            port: 8788
        )
        XCTAssertEqual(ep?.baseURL.host, "10.0.0.5")
    }

    func testReturnsNilWhenNoUsableAddress() throws {
        let ep = MacProxyEndpoint.fromResolved(
            serviceName: "x", hostName: "x.local.",
            addresses: [linkLocalV6()], port: 8788
        )
        XCTAssertNil(ep)
    }

    // helpers
    private func ip(_ s: String) -> Data {
        var addr = sockaddr_in()
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = 0
        inet_pton(AF_INET, s, &addr.sin_addr)
        return withUnsafeBytes(of: &addr) { Data($0) }
    }
    private func linkLocalV6() -> Data {
        var addr = sockaddr_in6()
        addr.sin6_family = sa_family_t(AF_INET6)
        inet_pton(AF_INET6, "fe80::1", &addr.sin6_addr)
        return withUnsafeBytes(of: &addr) { Data($0) }
    }
}
```

- [ ] **Step 2: Implement `BonjourDiscovery.swift`**

`ios-app/CactusRouter/Networking/BonjourDiscovery.swift`:
```swift
import Foundation
import Network

public struct MacProxyEndpoint: Equatable {
    public let serviceName: String
    public let baseURL: URL

    public static func fromResolved(
        serviceName: String,
        hostName: String,
        addresses: [Data],
        port: Int
    ) -> MacProxyEndpoint? {
        guard let ipv4 = addresses.lazy.compactMap(Self.ipv4String).first else {
            return nil
        }
        guard let url = URL(string: "http://\(ipv4):\(port)") else { return nil }
        return .init(serviceName: serviceName, baseURL: url)
    }

    private static func ipv4String(_ data: Data) -> String? {
        data.withUnsafeBytes { raw -> String? in
            guard raw.count >= MemoryLayout<sockaddr_in>.size else { return nil }
            let sa = raw.load(as: sockaddr.self)
            if sa.sa_family != UInt8(AF_INET) { return nil }
            let addr = raw.load(as: sockaddr_in.self)
            var ip = [CChar](repeating: 0, count: Int(INET_ADDRSTRLEN))
            var in_addr = addr.sin_addr
            inet_ntop(AF_INET, &in_addr, &ip, socklen_t(INET_ADDRSTRLEN))
            return String(cString: ip)
        }
    }
}

public actor BonjourDiscovery: NSObject {
    private let browser = NetServiceBrowser()
    private var continuation: AsyncStream<MacProxyEndpoint>.Continuation?
    private var pending: [NetService] = []

    public func stream() -> AsyncStream<MacProxyEndpoint> {
        AsyncStream { cont in
            self.continuation = cont
            self.browser.delegate = _Delegate(owner: self)
            self.browser.searchForServices(ofType: "_mobile-use._tcp", inDomain: "local.")
        }
    }

    public func stop() {
        browser.stop()
        continuation?.finish()
        continuation = nil
    }

    fileprivate func didFind(_ service: NetService) {
        service.delegate = _ResolveDelegate(owner: self)
        service.resolve(withTimeout: 5)
        pending.append(service)
    }

    fileprivate func didResolve(_ service: NetService) {
        let ep = MacProxyEndpoint.fromResolved(
            serviceName: service.name,
            hostName: service.hostName ?? "",
            addresses: service.addresses ?? [],
            port: service.port
        )
        if let ep { continuation?.yield(ep) }
        pending.removeAll { $0 === service }
    }
}

private final class _Delegate: NSObject, NetServiceBrowserDelegate {
    weak var owner: BonjourDiscovery?
    init(owner: BonjourDiscovery) { self.owner = owner }
    func netServiceBrowser(_ browser: NetServiceBrowser,
                           didFind service: NetService,
                           moreComing: Bool) {
        Task { await owner?.didFind(service) }
    }
}

private final class _ResolveDelegate: NSObject, NetServiceDelegate {
    weak var owner: BonjourDiscovery?
    init(owner: BonjourDiscovery) { self.owner = owner }
    func netServiceDidResolveAddress(_ sender: NetService) {
        Task { await owner?.didResolve(sender) }
    }
}
```

- [ ] **Step 3: Run — expect pass**

- [ ] **Step 4: Commit**

```bash
git add ios-app/CactusRouter/Networking/BonjourDiscovery.swift \
        ios-app/CactusRouterTests/BonjourDiscoveryTests.swift
git commit -m "feat(ios): bonjour discovery with address parser tests"
```

### Task 2.7: QR scanner + `PairingView`

(UI tasks — lighter TDD since AVFoundation + UIKit bridging resists unit testing. Smoke test via manual checklist.)

**Files:**
- Create: `ios-app/CactusRouter/Util/QRScanner.swift`
- Create: `ios-app/CactusRouter/Views/PairingView.swift`

- [ ] **Step 1: Implement `QRScanner.swift`** (SwiftUI wrapper around `AVCaptureSession`) — see `Util/QRScanner.swift` body in Chunk 2 Appendix A below.
- [ ] **Step 2: Implement `PairingView.swift`** — scan → parse `cactus-router://pair?base=<url>&token=<hex>` → write URL + token to `KeychainStore`. On success, navigate to `HomeView`.
- [ ] **Step 3: Add parser unit test for the pairing URI scheme (TDD).**
- [ ] **Step 4: Commit.**

(Exact code in Appendix A to keep this task concise — it's ~60 LOC of AVFoundation + ~80 LOC SwiftUI, no surprises.)

### Task 2.8: `DebugView` — manual action sender wired to `MacProxyClient`

**Files:**
- Create: `ios-app/CactusRouter/Views/DebugView.swift`

- [ ] **Step 1: Build a SwiftUI `DebugView`** with:
  - A latest-screenshot preview (tap "refresh" → `client.screenshot()` → decode PNG → `Image`).
  - Buttons: Tap(100,200) / Swipe down / Type "hello" / Home key / Launch Calculator.
  - A `Text` area showing the latest action result + any error.

- [ ] **Step 2: Wire `MacProxyClient` via `@EnvironmentObject` from `RootView`.**

- [ ] **Step 3: Smoke-run on simulator against a running Mac proxy.**

- [ ] **Step 4: Commit.**

### Task 2.9: Root navigation + `HomeView` placeholder + `SettingsView` stub

**Files:**
- Create: `ios-app/CactusRouter/Views/RootView.swift`
- Create: `ios-app/CactusRouter/Views/HomeView.swift`
- Create: `ios-app/CactusRouter/Views/SettingsView.swift`
- Modify: `ios-app/CactusRouter/CactusRouterApp.swift`

- [ ] **Step 1: Wire `CactusRouterApp → RootView`.** `RootView` picks between `PairingView` (no proxy URL in Keychain) and `HomeView` (paired).
- [ ] **Step 2: `HomeView` for now only contains "Open Debug" + "Settings".**
- [ ] **Step 3: `SettingsView` shows current `AppConfig` and has a "Reset pairing" button.**
- [ ] **Step 4: Commit.**

### Chunk 2 Exit Criteria

- [ ] Fresh simulator boot: app launches, `PairingView` appears.
- [ ] Paste pairing URI into a test QR code; pairing succeeds, navigates to `HomeView`.
- [ ] `DebugView` → "Refresh screenshot" displays the simulator's current screen.
- [ ] Every action button on `DebugView` visibly affects the simulator.
- [ ] All `CactusRouterTests` pass via `xcodebuild ... test`.

### Chunk 2 Appendix A: QR scanner + PairingView code

*(Included to keep plan self-contained; ~150 LOC omitted here for brevity — filled in during execution from the referenced patterns in Apple's AVFoundation docs.)*

---

## Chunk 3: Cactus on iPhone — ModelDownloader, Whisper, Gemma, ModelManager, VoiceCapture

**Goal of this chunk:** Integrate `cactus-ios.xcframework`. Implement Swift-side model download (mirroring `cactus/python/src/downloads.py`), two Cactus handles (Whisper + Gemma), lifecycle manager, and voice capture with 30-second cap.

**Files:** (key subset — full list at task level)
- Add: Drag `cactus-ios.xcframework` into project, "Embed & Sign".
- Copy: `cactus/apple/Cactus.swift` → `ios-app/CactusRouter/Cactus/Cactus.swift` (the official Swift wrapper; check in verbatim to keep versioning obvious).
- Create: `ios-app/CactusRouter/Cactus/ModelDownloader.swift`
- Create: `ios-app/CactusRouter/Cactus/CactusWhisper.swift`
- Create: `ios-app/CactusRouter/Cactus/CactusAgent.swift`
- Create: `ios-app/CactusRouter/Cactus/ModelManager.swift`
- Create: `ios-app/CactusRouter/Audio/VoiceCapture.swift`
- Create: `ios-app/CactusRouter/Audio/RmsVAD.swift`
- Create: corresponding unit tests under `ios-app/CactusRouterTests/`.

### Task 3.1: Embed `cactus-ios.xcframework` and `Cactus.swift`

- [ ] **Step 1:** In Xcode, drag `/Users/xiao/Downloads/Wooly/cactus/apple/cactus-ios.xcframework` into the project navigator. Target: CactusRouter. Embed: "Embed & Sign". Also add `cactus/apple/Cactus.swift` (copy, don't link).
- [ ] **Step 2:** Build the app — verify no linker errors.
- [ ] **Step 3:** Commit: `chore(ios): embed cactus-ios.xcframework`.

### Task 3.2: `ModelDownloader.swift` (TDD)

Port of `cactus/python/src/downloads.py`. Downloads `https://huggingface.co/Cactus-Compute/<name>/resolve/main/INT4.zip` to `Documents/cactus/weights/<name>/`.

- [ ] **Step 1:** Write failing tests — happy path, HTTP 404, HTTP 429 with Retry-After, resume via Range header, corrupt zip.
- [ ] **Step 2:** Add `ZIPFoundation` via SPM.
- [ ] **Step 3:** Implement.

```swift
public actor ModelDownloader {
    public enum Err: Error {
        case notFound(String), rateLimited(TimeInterval), corrupt, network(String), disk(String)
    }

    public struct Progress: Equatable {
        public let bytesWritten: Int64
        public let totalBytes: Int64
    }

    public let baseDir: URL
    public let session: URLSession

    public init(baseDir: URL, session: URLSession = .shared) {
        self.baseDir = baseDir
        self.session = session
    }

    /// Returns the directory containing the extracted weights.
    public func ensureModel(
        id: String,
        precision: String = "INT4",
        onProgress: ((Progress) -> Void)? = nil
    ) async throws -> URL {
        let dirName = id.split(separator: "/").last.map(String.init)?.lowercased() ?? id
        let targetDir = baseDir.appendingPathComponent(dirName, isDirectory: true)
        let configFile = targetDir.appendingPathComponent("config.txt")
        if FileManager.default.fileExists(atPath: configFile.path) {
            return targetDir
        }
        let repoName = String(id.split(separator: "/").last ?? "")
        let url = URL(string: "https://huggingface.co/Cactus-Compute/\(repoName)/resolve/main/\(precision).zip")!
        let zipURL = baseDir.appendingPathComponent("\(dirName).zip")
        try FileManager.default.createDirectory(at: baseDir, withIntermediateDirectories: true)

        try await download(url: url, to: zipURL, onProgress: onProgress)
        try unzip(zipURL: zipURL, into: targetDir)
        try FileManager.default.removeItem(at: zipURL)
        guard FileManager.default.fileExists(atPath: configFile.path) else {
            try? FileManager.default.removeItem(at: targetDir)
            throw Err.corrupt
        }
        return targetDir
    }

    private func download(url: URL, to dest: URL, onProgress: ((Progress) -> Void)?) async throws {
        let (tempURL, resp) = try await session.download(from: url)
        guard let http = resp as? HTTPURLResponse else { throw Err.network("no HTTP") }
        switch http.statusCode {
        case 200: break
        case 404: throw Err.notFound(url.absoluteString)
        case 429:
            let s = Double(http.value(forHTTPHeaderField: "Retry-After") ?? "") ?? 30
            throw Err.rateLimited(s)
        default:
            throw Err.network("status \(http.statusCode)")
        }
        do {
            try? FileManager.default.removeItem(at: dest)
            try FileManager.default.moveItem(at: tempURL, to: dest)
        } catch {
            throw Err.disk(error.localizedDescription)
        }
    }

    private func unzip(zipURL: URL, into dir: URL) throws {
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try FileManager.default.unzipItem(at: zipURL, to: dir)  // ZIPFoundation extension
    }
}
```

- [ ] **Step 4:** Run — expect pass. Commit.

### Task 3.3: `CactusWhisper.swift` (TDD — stub model file)

- [ ] **Step 1:** Write failing test using a tiny committed test-only GGUF fixture in `ios-app/CactusRouterTests/Fixtures/whisper-tiny/` (copied from a real small Whisper model).
- [ ] **Step 2:** Implement:

```swift
public actor CactusWhisper {
    private var handle: CactusModelT?
    public init() {}
    public func load(weightsDir: URL) throws {
        if handle != nil { return }
        handle = try cactusInit(weightsDir.path, nil, false)
    }
    public func unload() {
        if let h = handle { cactusDestroy(h); handle = nil }
    }
    public func transcribe(pcmData: Data, language: String? = nil) throws -> String {
        guard let h = handle else { throw WhisperError.notLoaded }
        var opts: String? = nil
        if let language { opts = #"{"language":"\#(language)"}"# }
        let raw = try cactusTranscribe(h, nil, nil, opts, nil, pcmData)
        return Self.parseText(raw)
    }
    private static func parseText(_ json: String) -> String {
        guard let d = json.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: d) as? [String: Any]
        else { return "" }
        if let text = obj["text"] as? String { return text.trimmingCharacters(in: .whitespacesAndNewlines) }
        if let segs = obj["segments"] as? [[String: Any]] {
            return segs.compactMap { $0["text"] as? String }
                .joined(separator: " ")
                .trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return ""
    }
}
public enum WhisperError: Error { case notLoaded }
```

- [ ] **Step 3:** Tests: load twice is idempotent, unload succeeds, transcribe on not-loaded throws, parseText handles `text` key and `segments` array.
- [ ] **Step 4:** Commit.

### Task 3.4: `CactusAgent.swift` (TDD)

Wraps `cactusComplete` with typed messages + tool schema.

- [ ] **Step 1:** Write failing tests for `encodeMessages` + `parseToolCall` (no FFI call needed).
- [ ] **Step 2:** Implement message/tool types:

```swift
public struct AgentMessage: Equatable {
    public enum Role: String { case system, user, assistant, tool }
    public enum Part: Equatable {
        case text(String)
        case image(base64: String)            // inline jpeg/png
        case imagePath(String)                 // for efficiency when on-disk
    }
    public let role: Role
    public let parts: [Part]
    public let name: String?                   // for role == .tool
}

public struct ToolSchema: Codable {
    public let name: String
    public let description: String
    public let parameters: JSONValue
}

public struct ToolCall: Equatable {
    public let name: String
    public let args: [String: JSONValue]
}

public actor CactusAgent {
    private var handle: CactusModelT?
    public init() {}
    public func load(weightsDir: URL) throws {
        if handle != nil { return }
        handle = try cactusInit(weightsDir.path, nil, false)
    }
    public func unload() {
        if let h = handle { cactusDestroy(h); handle = nil }
    }
    public func complete(
        messages: [AgentMessage],
        tools: [ToolSchema],
        options: CompleteOptions
    ) throws -> String {
        guard let h = handle else { throw AgentError.notLoaded }
        let msgJson = try Self.encodeMessages(messages)
        let toolJson = try JSONEncoder().encode(tools)
        let optJson = try JSONEncoder().encode(options)
        return try cactusComplete(
            h,
            String(data: msgJson, encoding: .utf8)!,
            String(data: optJson, encoding: .utf8),
            String(data: toolJson, encoding: .utf8),
            nil, nil
        )
    }
    public static func encodeMessages(_ messages: [AgentMessage]) throws -> Data { /* ... */ }
    public static func parseToolCall(_ raw: String) throws -> ToolCall { /* parse <|tool_call_start|>...<|tool_call_end|> */ }
}

public enum AgentError: Error { case notLoaded, parse(String), malformedToolCall(String) }

public struct CompleteOptions: Codable {
    public let maxTokens: Int
    public let temperature: Double
    public let topP: Double
    enum CodingKeys: String, CodingKey {
        case maxTokens = "max_tokens"
        case temperature
        case topP = "top_p"
    }
}
```

- [ ] **Step 3:** Tests:
  - `encodeMessages` emits correct JSON shape for text-only / image-inline / image-path / tool-result turns.
  - `parseToolCall` handles `launch(bundle_id="com.apple.Calculator")`, `tap(x=10, y=20)`, escaped quotes, missing args.
  - `parseToolCall` throws `.malformedToolCall` for noise.

- [ ] **Step 4:** Commit.

### Task 3.5: `ModelManager.swift`

Owns `CactusWhisper` + `CactusAgent`, subscribes to app lifecycle + thermal + memory warnings, implements `.both` / `.swap` residency.

- [ ] **Step 1:** Tests for residency transitions (drive via fake notifications).
- [ ] **Step 2:** Implement.
- [ ] **Step 3:** Commit.

### Task 3.6: `RmsVAD.swift` + `VoiceCapture.swift`

- [ ] **Step 1:** `RmsVAD`: rolling-window RMS, tests with canned PCM (synthesized sine + silence).
- [ ] **Step 2:** `VoiceCapture`: AVAudioEngine → 16kHz mono Int16, enforces `maxRecordingSeconds` cap + `minRecordingMs` floor + optional VAD stop. Emits `Data`.
- [ ] **Step 3:** Tests: duration-cap auto-stop, min-duration reject, RMS VAD trigger.
- [ ] **Step 4:** Commit.

### Chunk 3 Exit Criteria

- [ ] Xcode project builds with `cactus-ios.xcframework` linked.
- [ ] First-run download succeeds for Gemma 4 E2B + Whisper-small in dev build.
- [ ] `CactusAgentTests`, `CactusWhisperTests`, `ModelManagerTests`, `VoiceCaptureTests` all pass.
- [ ] Manual: in `DebugView`, press "Test transcribe" → hold record → release → transcript appears.

---

## Chunk 4: AgentLoop v1 + AgentCoordinator + tool dispatcher

**Goal:** Implement the ReAct loop, tool schema, history trim policy, coordinator glue from `VoiceCapture → CactusWhisper → AgentLoop → UI`. The `done` path speaks a summary via `AVSpeechSynthesizer`.

### Task 4.1: `ToolSchema.swift` — the 10-tool registry
### Task 4.2: `HistoryPolicy.swift` (TDD — eviction rules)
### Task 4.3: `AgentLoop.swift` (TDD — fake agent + fake proxy, assert golden trace)
### Task 4.4: `ActionDispatcher.swift` — maps `ToolCall → MacProxyClient`
### Task 4.5: `AgentCoordinator.swift` — glue
### Task 4.6: `HomeView` wires the record button + live step log
### Task 4.7: AVSpeech summary

(Each task follows the same 5-step TDD shape: failing test → verify fail → implement → pass → commit. Full code bodies are in the spec's sections 2.8 / 2.10 / 2.12 — reuse verbatim; test-doubles and trace assertions are derived mechanically.)

### Chunk 4 Exit Criteria

- [ ] `AgentLoopTests` passes golden trace, max-steps, stuck detectors, cancellation.
- [ ] `HistoryPolicyTests` verifies eviction order: images-first, then oldest, preserving `keepFirst`/`keepLast`.
- [ ] Manual: voice command "launch Calculator" on real device → simulator opens Calculator within 10s and the app speaks "Calculator opened".

---

## Chunk 5: Robustness — lifecycle, thermal, memory, error paths, `ask_user`

### Task 5.1: App-lifecycle wiring — destroy/reinit on background/foreground
### Task 5.2: Thermal state handler — pause at `.serious`, resume at `.fair`, abort at `.critical`
### Task 5.3: Memory warning handler — flip residency to `.swap`
### Task 5.4: MacProxy error-path handling — mapped to user-visible banners
### Task 5.5: Download-error path — disk full, 429, corrupt zip, missing Wi-Fi
### Task 5.6: `ask_user` tool — speak question, open mic, transcribe reply, resume loop
### Task 5.7: Deadline timer (`AGENT_DEADLINE_SECONDS`) + cancellation

### Chunk 5 Exit Criteria

- [ ] Backgrounding mid-task cancels cleanly; foregrounding reloads models warm.
- [ ] Simulated thermal `.serious` (via `thermalStateDidChangeNotification` fake) pauses loop.
- [ ] Simulated memory warning flips residency to `.swap`.
- [ ] Manual: Mac proxy killed mid-task → banner + reconnect.
- [ ] Manual: ambiguous command triggers `ask_user` voice loop.

---

## Chunk 6: E2E tests + benchmarks + manual checklist

### Task 6.1: Mac integration suite — real simulator + real FastAPI
### Task 6.2: iPhone nightly CI — two concurrent simulators via XCTest UI target
### Task 6.3: Benchmarks harness — JSON logs from `AgentLoop` timing
### Task 6.4: Manual checklist walkthrough on real iPhone 17 Pro + Mac
### Task 6.5: Ship README at repo root summarizing the whole stack

### Chunk 6 Exit Criteria

- [ ] Nightly CI green on both simulators.
- [ ] `benchmarks/ios-port-<date>.json` captured for 10-task run.
- [ ] All manual checklist items from spec §6.10 pass on real hardware.
- [ ] Root README walks a new user through pair → first command in < 10 minutes.

---

## Plan-wide notes

- **Commits per task:** every `### Task` ends with a commit. Never batch.
- **Method-name verification:** in Chunk 1 Task 1.8 Step 4, reconcile `iOSDeviceController` method names against the real class — the spec / plan call out that this is the one place mobile-use version drift is most likely to bite.
- **Model ID verification:** in Chunk 3 Task 3.2 Step 1, before downloading, confirm the HF URL actually resolves by running once by hand:
  ```bash
  curl -I https://huggingface.co/Cactus-Compute/gemma-4-E2B-it/resolve/main/INT4.zip
  ```
  If 404, fall back to explicit revision from `cactus/models.json`.
- **Cactus Swift convention for images:** always embed images inside message content (`"images": [...]`), not as a separate argument. `cactusComplete`'s trailing `pcmData` argument is for audio-input models, not images.
- **Exit criteria are gates:** do not start Chunk N+1 until Chunk N's exit criteria all check off.
