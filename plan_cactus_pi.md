# Plan: Port Cactus Engine onto Raspberry Pi 4

> Target architecture: **iOS app** records audio → **Pi 4** runs Cactus (Whisper STT + Qwen3-0.6B intent + cloud fallback) → emits JSON tool call → **Mac** mobile-use executes on iOS Simulator. End-to-end over Tailscale.

---

## 1. What Cactus Is (relevant facts)

From `cactus/llms.txt` + `cactus/graphify-out`:
- **Three layers:** Kernels (ARM SIMD, explicitly lists Pi), Graph (zero-copy tensor), Engine (OpenAI-compat chat + tool calling + transcription + cloud handoff).
- **Pi 4 is a first-class target.** Cactus Kernels enumerate Apple/Snapdragon/Google Tensor/Exynos/MediaTek/**Raspberry Pi**.
- **Models built in:** Qwen3 (we want 0.6B, image says "0.8B"; closest pre-converted is 0.6B — clarify), Whisper (`model_whisper.cpp`), Gemma 3, LFM2, Parakeet, Nomic Embed, Silero VAD.
- **Quantization:** INT4 / INT8. Qwen3-0.6B INT4 ≈ 400 MB on disk, ~600 MB resident.
- **Cloud handoff baked in.** `cactus_router.py` already returns `function_calls` + `text`. `cactus_complete` accepts a cloud-handoff option; engine signals when on-device confidence is low. Surfaces in graph as community 2 ("call_cloud_endpoint", "cloud_complete_request", "cloud_transcribe_request").
- **Python entry points** the bridge already uses:
  - `src.downloads.ensure_model(name)` — pulls from HuggingFace `Cactus-Compute`
  - `src.cactus.cactus_init(weights, vocab, mmap)` → handle
  - `src.cactus.cactus_complete(handle, messages_json, opts_json, tools_json, ...)` → `{response, function_calls}`
  - `src.cactus.cactus_destroy(handle)`

## 2. What Wooly Already Has (Mac-only today)

- `bridge/cactus_router.py` — wraps `cactus_complete` for chat + tool calling.
- `bridge/openai_shim.py` — FastAPI app exposing `/v1/models` + `/v1/chat/completions` over `127.0.0.1:8787`.
- `bridge/mobile_use_adapter.py` — points mobile-use's planner LLMConfig at the local shim.
- `bridge/cli.py` — boots Cactus → shim → Agent in one process; one-shot or REPL.
- mobile-use SDK (`minitap-mobile-use>=0.5`) drives iOS Simulator via idb.
- 17 pytest tests cover shim/agent_thoughts/tool schema.

**Insight from graphify on mobile-use:** the SDK's hot path is `Agent.run_task(goal=str)` which runs the planner/cortex/executor/orchestrator multi-agent loop (community 0/12 + hyperedge "Multi-Agent Reasoning Loop"). Each role calls the OpenAI-compat shim 7× per `run_task`. We do **not** need to change the SDK — only relocate the shim and inject an audio→text frontend.

## 3. Pi 4 Constraints

| Resource | Value | Implication |
|---|---|---|
| RAM | 3.8 GiB free 3.5 GiB | Qwen3-0.6B INT4 (~600 MB) + Whisper tiny (~75 MB) + FastAPI (~80 MB) + Tailscale + dnsmasq → ~1 GB working set, comfortable |
| CPU | Cortex-A72 4× | Cactus ARM SIMD (NEON) kernels target this directly. Expect ~15–25 tok/s on Qwen3-0.6B INT4, Whisper tiny ~0.3× realtime on 4 cores |
| Disk | 18 GB free | Plenty for models + build artifacts |
| GPU/NPU | VideoCore VI (no Cactus support) | CPU-only inference; matches Cactus's "today CPU + Apple NPU only" note in README |
| Power | `vcgencmd get_throttled = 0x50005` | Under-voltage history. Need decent PSU under sustained inference (~5W spike). |
| OS | DietPi/Bookworm aarch64 | Cactus build needs `cmake`, `g++ ≥ 11`, libcurl-dev (already lists `libs/curl`) |

## 4. Latency Budget (rough)

| Stage | Time |
|---|---|
| iOS audio capture (push-to-talk, ~3 s clip) | user controlled |
| Upload over Tailscale (WAV 16k mono ≈ 96 KB) | <100 ms |
| Whisper-tiny on Pi (3 s clip) | 1.5–3 s |
| Qwen3-0.6B intent (~80 output tokens) | 2–4 s |
| JSON forward Pi → Mac | <50 ms |
| mobile-use planner loop (7 calls × ~3 s on Mac) — *this dominates* | 15–25 s per goal |
| Per-action idb execution | 0.5–2 s |
| **End-to-end button-press → sim animation** | **20–35 s** |

Two things keep this from hurting more: (a) the heavy LLM loop (7 roles) is on the **Mac** running cactus locally there too — we are NOT moving the planner LLM onto Pi (way too slow with 7×0.6B calls per task); (b) only the **voice→intent** front half lives on Pi.

> ⚠ **Re-read the diagram.** It implies the Pi runs the LLM that produces the JSON. If we put the *entire planner loop* (7 mobile-use roles) on the Pi we get 30–60 s per planner step → minutes per task. Recommend **Pi = STT + intent classification only**; mobile-use's internal LLM stays on Mac (still served by Cactus on Mac, or by Pi if we accept the slowdown). I'll surface this as **Decision A** below.

## 5. Architecture Decisions (call before coding)

### Decision A — Where does mobile-use's planner LLM run?
- **A1 (recommended):** Pi runs only audio→intent ("open Safari and search for pizza"). Mac runs mobile-use *and* its own local Cactus shim for the planner loop. Wooly mostly keeps current shape.
- **A2 (matches diagram literally):** Pi runs everything LLM. Mac is just an idb executor + intent receiver. Cleaner separation, painful latency.
- **A3 (hybrid):** Pi handles intent extraction *and* per-action planner calls; Mac runs only mobile-use cortex/executor. Most surgery for least benefit.

→ **Pick A1** unless you have a reason to keep Mac LLM-free.

### Decision B — Pi ↔ Mac transport
- **B1:** Tailscale + plain HTTPS on tailnet IP/MagicDNS (`http://dietpi:9100/v1/intent`). Already half-built (Tailscale running both ends).
- **B2:** WebSocket so Pi can push intents *and* status streams back. More code; better UX (live progress on iOS).

→ **B2** if iOS UX matters; **B1** for v1.

### Decision C — STT engine
- **C1:** Cactus's bundled WhisperModel (`cactus/cactus/models/model_whisper.cpp`). Same engine, same FFI, no extra deps. Slow — 0.3× realtime tiny model.
- **C2:** `whisper.cpp` standalone, `tiny.en` model, NEON build. Faster (0.5–1× realtime).
- **C3:** Cloud (OpenAI Whisper API) by default; on-device only when offline. Cheapest engineering, costs $/use, needs key.

→ **C1** to stay in-engine + use cactus's existing cloud-handoff plumbing. **C2** if you measure C1 too slow.

### Decision D — Cloud fallback identity
Cactus's cloud handoff calls `https://api.cactuscompute.com/...` (per `bridge.config.cactus_cloud_*` if exists; else default). Need a Cactus Cloud API key OR rewire `call_cloud_endpoint` to use OpenAI/Anthropic. Keep this server-side on Pi — never embed in iOS app (CLAUDE.md: no secret keys in clients).

## 6. Target Repo Layout

```
Wooly/
├── bridge/                  # Mac side — mobile-use driver + intent receiver
│   ├── cli.py               # boots Mac shim + adapter (unchanged for A1)
│   ├── cactus_router.py     # unchanged
│   ├── openai_shim.py       # unchanged (Mac-local)
│   ├── mobile_use_adapter.py
│   └── intent_receiver.py   # NEW: HTTP endpoint Pi POSTs intents to
├── pi-engine/               # NEW — runs on Pi
│   ├── server.py            # FastAPI: /v1/audio/intent, /v1/healthz
│   ├── cactus_router.py     # copy of bridge/cactus_router.py (Pi-side)
│   ├── whisper_router.py    # NEW: WhisperModel wrapper
│   ├── forwarder.py         # POST to Mac intent_receiver
│   ├── config.py            # pydantic-settings, env-driven
│   ├── deploy/
│   │   ├── wooly-pi.service # systemd unit
│   │   └── install.sh       # one-shot installer
│   └── tests/
├── ios-app/                 # NEW — Swift / SwiftUI
│   ├── WoolyApp.swift
│   ├── Recorder.swift       # AVAudioRecorder, WAV 16k mono
│   ├── PiClient.swift       # URLSession multipart upload
│   └── ContentView.swift    # action button + status
├── cactus/                  # already vendored
└── tests/                   # add e2e harness
```

## 7. Phased Build Plan

### Phase 0 — Validate Cactus on Pi (½ day)
- [ ] SSH `pi`, install build deps: `apt install -y cmake g++ libcurl4-openssl-dev pkg-config python3-dev`.
- [ ] `git clone cactus` onto Pi, `source ./setup && cactus build --python` — confirms aarch64 NEON build succeeds.
- [ ] `cactus download Qwen/Qwen3-0.6B`, `cactus download Cactus-Compute/whisper-tiny-int8` (or whatever the SKU is — check `cactus/models.json`).
- [ ] Smoke test: `python -c "from src.cactus import cactus_init; ..."` produces a token from a 5-token prompt.
- **Exit criteria:** Pi prints first token, no segfaults, RSS stays under 1.5 GB.

### Phase 1 — Pi inference HTTP endpoint (1 day)
- [ ] Copy `bridge/cactus_router.py` → `pi-engine/cactus_router.py`.
- [ ] Write `pi-engine/server.py`:
  - `POST /v1/intent {transcript: str, tools: [...]}` → returns `{function_calls, text}` using existing `CactusRouter.complete`.
  - `GET /v1/healthz` returns model status + RSS.
- [ ] systemd service runs server on `0.0.0.0:9100` as user `root` (DietPi convention) under `/opt/wooly-pi`.
- [ ] Bind only to Tailscale interface (`tailscale0`) for security: pass `--host 100.85.125.15` or use socket activation with `IPAddressAllow=`.
- **Exit criteria:** From Mac, `curl http://dietpi:9100/v1/intent -d '{"transcript":"open safari"}'` returns a tool call JSON in <5 s.

### Phase 2 — Add Whisper STT (1 day)
- [ ] `pi-engine/whisper_router.py` — wrap Cactus `WhisperModel` (or whisper.cpp) in `transcribe(wav_bytes) → str`.
- [ ] Extend `server.py`: `POST /v1/audio/intent` (multipart: `audio=@clip.wav`, `tools=...`) → runs STT, then intent, returns `{transcript, function_calls, text, used_cloud: bool}`.
- [ ] Add cloud-handoff path: if Cactus emits `cloud_handoff: true`, route to cloud via `bridge/config.cactus_cloud_*` keys (server-side env vars).
- **Exit criteria:** `curl -F audio=@hello.wav http://dietpi:9100/v1/audio/intent` returns transcript + tool call.

### Phase 3 — Mac intent receiver (½ day)
- [ ] `bridge/intent_receiver.py` — small FastAPI on `0.0.0.0:9200` (also Tailscale-bound).
- [ ] `POST /v1/execute {goal: str | function_call: {...}}` → calls existing `MobileUseAdapter.run_task(goal=...)`.
  - If `function_call` is given, render to a goal string the planner understands (e.g. `open_app("Safari")`).
- [ ] Auth: shared bearer token (`WOOLY_SHARED_KEY` env both ends).
- [ ] Refactor `bridge/cli.py` to optionally launch the receiver as a coroutine alongside the shim.
- **Exit criteria:** From Pi, `curl http://mac.tailnet:9200/v1/execute -d '{"goal":"open safari"}'` causes the iOS Simulator to open Safari.

### Phase 4 — Pi forwards Pi→Mac (¼ day)
- [ ] `pi-engine/forwarder.py` — async httpx client, retries, backoff.
- [ ] `server.py` extended: after intent extraction, POST to Mac receiver, await response, return final status to iOS.
- **Exit criteria:** `curl -F audio=@hello.wav http://dietpi:9100/v1/audio/intent` ends with iOS Simulator action *and* response carries `{executed: true, mac_status: ...}`.

### Phase 5 — iOS app (2 days)
- [ ] New Xcode project, SwiftUI single screen: big circular **Action** button.
- [ ] `Recorder.swift`: hold-to-talk, AVAudioRecorder → WAV 16 kHz mono PCM.
- [ ] `PiClient.swift`: multipart `POST https://<pi.tailnet>:9100/v1/audio/intent`, bearer auth from Keychain.
- [ ] Display transcript + execution status streamed back.
- [ ] **No secret keys in app.** Bearer is per-device, provisioned via QR or paste once.
- [ ] Tailscale iOS app must be installed and authenticated to the same tailnet (alternative: expose Pi via Cloudflare Tunnel for non-tailnet phones, but that adds attack surface).
- **Exit criteria:** Press button on device, speak, sim acts.

### Phase 6 — Cloud fallback wiring + observability (½ day)
- [ ] Confirm `cloud_handoff: true` triggers in noisy audio (record with background noise to test).
- [ ] Pi logs structured JSON (structlog) to journald: `event, transcript, model, used_cloud, latency_ms`.
- [ ] Mac mirrors: `event, function_call, mobile_use_step, latency_ms, success`.
- [ ] Add `/metrics` (Prometheus textfmt) on both ends for later dashboarding.
- **Exit criteria:** End-to-end run produces correlated traces across iOS → Pi → Mac.

### Phase 7 — Hardening (1 day)
- [ ] systemd `Restart=on-failure` + `RestartSec=5` on both Pi and Mac daemons.
- [ ] Tailscale ACLs: only iOS device tag and Mac tag can talk to Pi:9100; only Pi tag can talk to Mac:9200.
- [ ] Power: confirm Pi PSU sustained ≥3 A; under-voltage flag in `/v1/healthz` payload (parse `vcgencmd get_throttled`).
- [ ] Concurrency: hold a single Cactus model handle, mutex on `complete()` (Cactus FFI is not thread-safe per cactus_router design — single-threaded queue).
- [ ] Backpressure: reject parallel `/v1/audio/intent` calls with 429 while one is in flight.

---

## 8. iOS App Sequence (matches your diagram)

```
[Press Action Button]
        │
        ▼
[AVAudioRecorder starts, WAV 16k mono]
        │  (release to stop)
        ▼
[POST multipart → https://dietpi:9100/v1/audio/intent]
        │
        ▼
┌────────────────────────────────────────────┐
│ Pi 4 — pi-engine/server.py                │
│  1. Whisper(audio) → transcript            │
│  2. Cactus(transcript, tools) → calls      │
│     ├─ confidence high → on-device (Qwen)  │
│     └─ low / noisy   → cloud handoff       │
│  3. POST → http://mac:9200/v1/execute      │
└────────────────────────────────────────────┘
        │
        ▼
┌────────────────────────────────────────────┐
│ Mac — bridge/intent_receiver.py            │
│  4. MobileUseAdapter.run_task(goal)        │
│  5. mobile-use planner loop (Cactus on Mac)│
│  6. idb → iPhone Simulator                 │
└────────────────────────────────────────────┘
        │
        ▼
[Sim animates / completes goal]
        │
        ▼
[Result streamed back to iOS app]
```

## 9. Tool-Calling Schema (intent JSON contract)

The iOS app passes the same tool list mobile-use's planner already uses (or a curated subset for voice). Cactus returns:

```json
{
  "transcript": "open safari and search for pizza",
  "function_calls": [
    {"name": "run_mobile_use_goal", "arguments": {"goal": "open Safari and search for pizza"}}
  ],
  "text": "",
  "used_cloud": false,
  "confidence": 0.91
}
```

Single tool `run_mobile_use_goal(goal: string)` keeps the LLM output trivial — Pi's job is just speech→string. The full task graph stays inside mobile-use on Mac.

If you want richer routing (e.g. dispatch to non-mobile-use targets), expand to:
```
run_mobile_use_goal(goal)
open_app(name)
search_in_app(app, query)
send_message(contact, body)
...
```

## 10. Test Strategy

- Reuse 17 existing `bridge` tests on Mac side, untouched.
- **New `pi-engine/tests/`:**
  - `test_cactus_router.py` — smoke test against tiny prompt (mark `@pytest.mark.slow` if model load >5 s).
  - `test_server.py` — FastAPI TestClient, mock `CactusRouter` + `WhisperRouter`.
  - `test_forwarder.py` — httpx mock for Mac receiver.
- **e2e harness** (`tests/e2e/test_voice_to_sim.py`):
  - Boot Mac receiver + Pi server (or mock Pi), POST a recorded WAV ("open Safari"), assert idb screenshot shows Safari within 30 s.
- **Latency benchmarks** (`pytest-benchmark` already in `.benchmarks/`):
  - Whisper(3 s clip), Cactus(intent), end-to-end. Track regressions.

## 11. Risks & Mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Cactus build fails on Pi (compiler/libcurl version skew) | Med | Phase 0 gates everything; fall back to OpenAI Whisper API + remote Cactus on Mac (defeats purpose but unblocks iOS work) |
| Qwen3-0.6B intent quality too low for arbitrary speech | Med | Constrain to single tool `run_mobile_use_goal`; LLM only has to copy transcript into goal arg. Effectively impossible to get wrong |
| Pi under-voltage causes throttle/crash mid-inference | Med (already 0x50005) | Buy 5 V/3 A USB-C PSU; surface throttle bit in `/v1/healthz` |
| iOS Tailscale not feasible for end users | High (if shipping) | Phase 7 add Cloudflare Tunnel option with bearer auth; defer until needed |
| mobile-use planner loop too slow → app feels laggy | High | Show progressive status from Mac via SSE/WebSocket so user sees plan steps stream in |
| Cactus FFI thread-safety | High (latent) | Single-threaded queue around `complete()`; `asyncio.Lock` in server |
| iOS app shipping audio over WAN if Tailscale drops | Low | Pi only listens on tailscale0; if iOS leaves tailnet, request fails closed |

## 12. Quick "Does This Even Work?" Smoke Sequence

Run today (post-Phase 0):
```bash
# on Pi
ssh pi
sudo apt install -y cmake g++ libcurl4-openssl-dev pkg-config python3-dev python3-venv git
cd /opt && sudo git clone https://github.com/cactus-compute/cactus.git
cd cactus && python3 -m venv venv && source venv/bin/activate
source ./setup && cactus build --python   # 5-15 min on Pi 4
cactus download Qwen/Qwen3-0.6B
python3 -c "
from src.downloads import ensure_model
from src.cactus import cactus_init, cactus_complete, cactus_destroy
import json
w = ensure_model('Qwen/Qwen3-0.6B')
m = cactus_init(str(w), None, True)
print(cactus_complete(m, json.dumps([{'role':'user','content':'say hi in 3 words'}]), '{}', '[]', None, None))
cactus_destroy(m)
"
```
If that prints text in <30 s with steady RSS, all downstream phases are unblocked.

## 13. Out of Scope (intentionally)

- Android client (Cactus has Kotlin SDK; trivial later).
- iOS physical device control (Apple blocks idb on devices; sim-only is the constraint per current README).
- Streaming planner output to iOS during long tasks (Phase 7+).
- Multi-user / multi-Pi orchestration.
- On-device wake word ("hey wooly") — push-to-talk is enough for v1.

## 14. Decisions (locked 2026-04-19)

| # | Choice | Implication |
|---|---|---|
| Q1 | **A1** — Pi runs STT + intent only; Mac runs mobile-use planner via local Cactus | Mac unchanged; Pi gets new HTTP frontend |
| Q2 | **C1** — Cactus bundled `WhisperModel` | One engine, one FFI, cloud-handoff for free |
| Q3 | **Stub** — cloud-handoff hook present but no provider wired | `cloud_handoff: true` returns 503 in v1; provider plugged in later |
| Q4 | **Xcode sideload** | Bearer token provisioned manually per device; no App Store auth flow |
| Q5 | **Qwen3.5-0.8B** (`Qwen/Qwen3.5-0.8B` in Cactus HF) | Pre-converted; vision/completion/tools/embed capable. Vision unused in v1 |

## 15. Next Action

Phase 0 smoke test on Pi. Validates Cactus aarch64 build + Qwen3.5-0.8B inference. If green, Phases 1–7 unblocked.
