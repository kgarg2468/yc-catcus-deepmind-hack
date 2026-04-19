# Cactus iOS Port — Voice-Controlled Simulator Agent

**Date:** 2026-04-19
**Status:** Draft (approved during brainstorming, pending spec-review)
**Scope:** Port the `Pocket → Cactus → mobile-use` concept from a Mac-hosted bridge to a self-contained iOS app. The iPhone runs the entire agent (voice capture, on-device Whisper transcription, on-device Gemma 4 E2B VLM agent). The Mac becomes a thin WDA/idb proxy that drives an iPhone 17 Pro simulator. Pocket is removed from the design.

---

## 1. Goals and non-goals

### Goals
- **Self-contained iOS app** on real iPhone 17 Pro. User taps record, speaks, agent drives an iOS simulator on Mac.
- **On-device only** for intelligence: Whisper-small for STT, Gemma 4 E2B for the agent loop. Zero cloud LLM dependency after first-run model download.
- **mobile-use SDK parity for UI control:** reuse `minitap/mobile_use/controllers/*` verbatim on the Mac. No re-implementation of WDA or idb.
- **mobile-use perception parity:** feed the agent both the UI accessibility hierarchy (text) and the compressed screenshot (image), matching `agents/cortex/cortex.py`.
- **Operate on same-LAN only.** iPhone ↔ Mac over LAN via Bonjour + HTTP.

### Non-goals (v1)
- No Pocket device integration (explicitly removed).
- No real-device UI automation on iOS outside a simulator (Apple sandbox forbids it without dev entitlements).
- No Android support.
- No multi-user / hosted deployment.
- No offline first-run (model download requires Wi-Fi once).
- No background execution on iPhone — foreground app only.

---

## 2. Architecture

```
┌─────────────────── iPhone 17 Pro (real device, foreground app) ───────────────┐
│                                                                                │
│   [⏺ Record button] ──▶ VoiceCapture (AVAudioEngine, 16kHz mono Int16 PCM)    │
│                               │                                                │
│                               ▼                                                │
│                     CactusWhisper.transcribe()                                 │
│                       (Whisper-small int4, on-device)                          │
│                               │                                                │
│                               ▼                                                │
│                     AgentLoop.run(goal: transcript)                            │
│                               │                                                │
│                               ▼                                                │
│            ┌─────────────────────────────────────────┐                         │
│            │ CactusAgent (Gemma 4 E2B int4)          │                         │
│            │   input: goal + UI hierarchy + shot     │                         │
│            │   output: one tool call per step        │                         │
│            └──────────────────┬──────────────────────┘                         │
│                               │                                                │
│                               ▼                                                │
│                     MacProxyClient (LAN HTTP)                                  │
└───────────────────────────────┼────────────────────────────────────────────────┘
                                │
                                ▼
            ┌───────────────────────────────────────────────────┐
            │ Mac (only job: drive simulator)                   │
            │                                                   │
            │  WDA Proxy (FastAPI :8788)                        │
            │   wraps minitap/mobile_use/controllers/*          │
            │   routes: /screenshot /ui_tree /action/* /state   │
            │                                                   │
            │                   │                               │
            │                   ▼                               │
            │         iPhone 17 Pro simulator                   │
            │           WebDriverAgent + idb                    │
            └───────────────────────────────────────────────────┘
```

Key properties:
- iPhone is the brain. Mac is hands.
- Simulator runs on Mac (only place it can).
- Bonjour `_mobile-use._tcp.local.` for zero-config discovery.
- All config is `.env`-style and runtime-editable via Settings screen.

---

## 3. Components

### 3.1 Mac — WDA Proxy (`bridge/wda_proxy.py`)

FastAPI service on port 8788. Thin REST wrapper over existing mobile-use SDK primitives. Reuses `minitap/mobile_use/controllers/ios_controller.py`, `clients/wda_client.py`, `clients/idb_client.py` verbatim.

```
POST /screenshot       → {png_b64, width, height, scale}
GET  /ui_tree          → {accessibility_json}     (WDA /source)
GET  /state            → {bundle_id, device_info, sim_id}
POST /action/tap       → {x, y}
POST /action/tap_by_id → {accessibility_id}
POST /action/swipe     → {x1, y1, x2, y2, duration_ms}
POST /action/type      → {text}
POST /action/key       → {which: home|back|enter|escape|volume_up|volume_down}
POST /action/launch    → {bundle_id}
POST /action/wait      → {ms}
GET  /healthz
```

- Bonjour advertises via `zeroconf` Python lib: `_mobile-use._tcp.local.`.
- Bearer token (pre-shared via QR-code pairing) in `Authorization` header.
- Per-request `X-Trace-Id` header logged for end-to-end tracing.
- Target simulator: iPhone 17 Pro, UDID from `SIM_UDID` env var.

### 3.2 iPhone — SwiftUI app shell

- **Pairing screen:** scan QR from Mac → store proxy URL + bearer token in Keychain.
- **Home screen:** large record button (hold-to-record or tap-to-toggle), live VU meter while recording, transcript once released, agent step log.
- **Settings:** model picker (Gemma variants, Whisper sizes), all config-file values editable, manual model unload/reload, residency mode, debug toggle.
- `UIApplication.isIdleTimerDisabled = true` while foreground.

### 3.3 iPhone — `VoiceCapture.swift`

Captures 16kHz mono Int16 PCM via `AVAudioEngine` + `AVAudioSession` (category `.record`).

```swift
struct RecordingConfig {
    var maxDurationSec: Int        // hard cap (default 30)
    var silenceAutoStopMs: Int     // VAD stop (default 800; 0 = disabled)
    var minDurationMs: Int         // reject shorter (default 300)
    var sampleRate: Int = 16000
}
```

Stops on:
1. Button release.
2. VAD silence ≥ `silenceAutoStopMs`.
3. Wall-clock ≥ `maxDurationSec` (haptic + toast "30s max").

Discards if duration < `minDurationMs` (fat-finger protection).

VAD implementations:
- Default: **RMS-energy threshold** on raw PCM (~5 lines Swift, no extra model).
- Optional: **Silero VAD** via `cactusVad()` (enable with `USE_SILERO_VAD=true`).

### 3.4 iPhone — `CactusWhisper.swift`

Wraps `cactus-ios.xcframework`. Loads `openai/whisper-small` int4.

- `transcribe(pcmData: Data) async throws -> String` — calls `cactusTranscribe(handle, nil, nil, options, nil, pcmData)`.
- Auto-detect language via `cactusDetectLanguage` when no language preset.
- Custom vocabulary supported (future).

### 3.5 iPhone — `CactusAgent.swift`

Wraps `cactus-ios.xcframework`. Loads `google/gemma-4-E2B-it` int4 (multimodal: vision + audio + tools, apple-npu optimized).

- `complete(messages:, tools:, images:) async throws -> String` — calls `cactusComplete(handle, messagesJson, optionsJson, toolsJson, nil, nil)`. Images embedded **inside message content** per Cactus Swift README → "Usage" → "Basic Completion" note (vision/audio payloads attach as `"images"` / `"audio"` arrays inside a message's content, not as a separate function argument).
- Holds KV cache across steps for speed.
- Destroyed on `applicationDidEnterBackground`; re-initialized warm on foreground (~400ms).

### 3.6 iPhone — `ModelManager.swift`

Owns both Cactus handles. Tracks `residency: ModelResidency` (`.both` default).

- Subscribes to memory warnings → `.swap` mode (destroy Whisper when idle).
- Subscribes to `ProcessInfo.thermalStateDidChangeNotification`:
  - `.serious` → pause loop.
  - `.critical` → abort task, destroy Gemma, keep Whisper only.
- App lifecycle: foreground → init both; background → destroy both.

### 3.7 iPhone — `ModelDownloader.swift`

Port of `cactus/python/src/downloads.py`.

- `ensureModel(id:) async throws -> URL` — returns weights dir, downloads if missing.
- HF URL pattern: `https://huggingface.co/Cactus-Compute/<last-segment>/resolve/main/<PRECISION>.zip`.
- Streams zip via `URLSession` download task with progress callback.
- Unzips via `ZIPFoundation` Swift package.
- Verifies `config.txt` present post-extract.
- Settings screen exposes per-model delete, re-download, total disk usage.

**D1 (on-demand download) deployment:** first launch prompts "Download models (~1.7GB, Wi-Fi recommended)". IPA stays small (~20MB).

### 3.8 iPhone — `MacProxyClient.swift`

- `NetServiceBrowser` Bonjour discovery → URL cached to Keychain.
- `URLSession` async HTTP with bearer token + trace-id headers.
- Typed methods mirroring REST surface: `screenshot() -> UIImage`, `uiTree() -> UITree`, `state() -> DeviceState`, `tap`, `tap_by_id`, `swipe`, `type`, `key`, `launch`, `wait`.

### 3.9 iPhone — `AgentLoop.swift` (ReAct core)

```swift
enum AgentResult {
    case success(String)
    case maxStepsExceeded
    case stuck
    case cancelled
    case timeout
    case error(String)
}

actor AgentLoop {
    let agent: CactusAgent
    let proxy: MacProxyClient
    let policy: HistoryPolicy
    let tools = AgentTools.schema

    func run(goal: String, maxSteps: Int = 30) async throws -> AgentResult {
        var history: [Message] = [systemPrompt(tools: tools), .user(goal)]
        var lastScreenshotHash: String?
        var repeatCount = 0
        var lastAction: ToolCall?
        var actionRepeat = 0

        for step in 0..<maxSteps {
            if Task.isCancelled { return .cancelled }

            let shot = try await proxy.screenshot()
            let tree = try await proxy.uiTree()
            let state = try await proxy.state()

            // stuck detectors
            let hash = shot.pngData().sha256Prefix(16)
            repeatCount = (hash == lastScreenshotHash) ? repeatCount + 1 : 0
            if repeatCount >= 3 { return .stuck }
            lastScreenshotHash = hash

            history.append(.user([
                .text("App: \(state.bundleID)\nUI hierarchy:\n\(tree.prettyJSON)"),
                .image(shot.compressedJPEGBase64(maxDim: policy.screenshotMaxDim))
            ]))
            trimHistory(&history, policy: policy)

            // Images live inside `history` message content (Cactus vision
            // convention). The `images:` arg stays empty here on purpose.
            let resp = try await agent.complete(
                messages: history, tools: tools, images: [])
            let call = try ToolCallParser.parse(resp)
            history.append(.assistant(resp))

            // action-repeat detector
            actionRepeat = (call == lastAction) ? actionRepeat + 1 : 0
            if actionRepeat >= 3 { return .stuck }
            lastAction = call

            if call.name == "done" {
                return .success(call.args["summary"] as? String ?? "")
            }

            let result = try await dispatch(call)
            history.append(.toolResult(call.name, result))
        }
        return .maxStepsExceeded
    }
}
```

### 3.10 Tool schema (10 tools, mobile-use M3 parity)

```json
[
  {"name":"tap","parameters":{"x":"number","y":"number"}},
  {"name":"tap_by_id","parameters":{"accessibility_id":"string"}},
  {"name":"swipe","parameters":{"x1":"n","y1":"n","x2":"n","y2":"n","duration_ms":"n"}},
  {"name":"type","parameters":{"text":"string"}},
  {"name":"key","parameters":{"which":{"enum":["home","back","enter","escape","volume_up","volume_down"]}}},
  {"name":"launch","parameters":{"bundle_id":"string"}},
  {"name":"wait","parameters":{"ms":"number"}},
  {"name":"read_text","parameters":{}},
  {"name":"ask_user","parameters":{"question":"string"}},
  {"name":"done","parameters":{"summary":"string"}}
]
```

### 3.11 iPhone — `AgentCoordinator.swift`

Glue from VoiceCapture → Whisper → AgentLoop → UI:

```swift
func onRecordingFinished(_ pcm: Data) async {
    status = .transcribing
    let transcript = try await whisper.transcribe(pcmData: pcm)
    uiLog.append(.transcript(transcript))
    status = .running
    let result = try await agentLoop.run(goal: transcript)
    status = .idle
    speak(result.spokenSummary)
}
```

Handles `ask_user` tool: pause loop, speak question, open mic, transcribe reply, resume loop with injected user message.

### 3.12 History policy (configurable)

```swift
struct HistoryPolicy {
    var maxTurns: Int           // default 6
    var maxTokens: Int          // default 2500
    var keepFirst: Int          // default 2 (system + goal)
    var keepLast: Int           // default 3 (recent context)
    var dropImagesAfter: Int    // default 2 (older turns drop screenshots)
    var screenshotMaxDim: Int   // default 768
}
```

Eviction order when over budget:
1. Drop image parts from turns older than `dropImagesAfter`.
2. If still over: drop oldest eligible turn (not in `keepFirst`/`keepLast`).
3. Repeat until under both limits.

### 3.13 Config (`Documents/config.env`)

```
# Models
AGENT_MODEL=google/gemma-4-E2B-it
WHISPER_MODEL=openai/whisper-small

# Audio capture
MAX_RECORDING_SECONDS=30
SILENCE_AUTO_STOP_MS=800
MIN_RECORDING_MS=300
USE_SILERO_VAD=false
VAD_RMS_THRESHOLD=0.015

# History
MAX_STEPS=30
HISTORY_MAX_TURNS=6
HISTORY_MAX_TOKENS=2500
HISTORY_KEEP_FIRST=2
HISTORY_KEEP_LAST=3
HISTORY_DROP_IMAGES_AFTER=2

# Generation
TEMPERATURE=0.2
TOP_P=0.9
MAX_OUTPUT_TOKENS=512

# Perception
SCREENSHOT_MAX_DIM=768
INCLUDE_UI_TREE=true
INCLUDE_SCREENSHOT=true

# Runtime
RESIDENCY=both
AGENT_DEADLINE_SECONDS=90
```

Settings screen exposes all above as sliders/toggles. Live-reload — changes apply to next agent step without restart. Bearer token stored in Keychain, not in config file.

---

## 4. Data flow

### 4.1 First-launch setup (one-time)
1. Pair iPhone to Mac via QR (URL + token → Keychain).
2. Home screen prompts model download (~1.7GB, Wi-Fi recommended).
3. `ModelDownloader` streams + unzips Gemma 4 E2B and Whisper-small to `Documents/cactus/weights/`.
4. `ModelManager` initializes both handles (Gemma ~2-4s cold, Whisper ~500ms-1s cold).
5. Status: idle.

### 4.2 Steady-state run (per voice command)

```
T+0.0s   User taps record.
T+0.05s  VoiceCapture opens AVAudioEngine, 16kHz mono Int16 PCM.
T+0-3.5s User speaks: "open Spotify and play Frank Ocean"
T+3.5s   User releases (or VAD auto-stop or 30s cap).
T+3.55s  PCM Data emitted (~110KB for 3.5s).
T+3.56s  whisper.transcribe(pcmData: pcm)  → ~300ms on A19 NPU
T+3.85s  Transcript shown in UI.
T+3.86s  AgentLoop.run(goal: transcript).

  ── ReAct iteration 1 ────────────────────────────
  T+3.87s  proxy.screenshot() + uiTree() + state()  (~230ms combined)
  T+4.10s  History + trim; gemma.complete(...)      (~800-1200ms)
  T+4.95s  Tool call: launch(bundle_id="com.spotify.client")
  T+4.97s  proxy.launch → Mac → WDA
  T+5.40s  Spotify foreground.

  ── ReAct iterations 2-5 (tap search, type, tap artist, tap shuffle) ─
  T+10.95s Playback starts.

  ── ReAct iteration 6 ────────────────────────────
  T+12.10s Gemma: done(summary: "Playing Frank Ocean on shuffle")
  T+12.12s AVSpeechSynthesizer speaks summary; status → idle.
```

Per-step latency: ~1.2-2.0s. Task of 5-6 steps ends in ~9-12s after voice release.

### 4.3 Message format sent to Gemma each step

```json
[
  {"role":"system","content":"You control an iOS app. Pick one tool per turn. User may speak informally — map to concrete UI actions. Reply with <|tool_call_start|>name(arg=val)<|tool_call_end|>."},
  {"role":"user","content":"open Spotify and play Frank Ocean"},
  {"role":"user","content":[
    {"type":"text","text":"App: com.apple.springboard\nUI hierarchy:\n<JSON>"},
    {"type":"image","images":["data:image/jpeg;base64,..."]}
  ]},
  {"role":"assistant","content":"<|tool_call_start|>launch(bundle_id=\"com.spotify.client\")<|tool_call_end|>"},
  {"role":"tool","content":"{\"name\":\"launch\",\"content\":{\"ok\":true}}"}
]
```

Images are embedded per Cactus Swift README convention (line 107).

### 4.4 B2 degraded mode
Same loop with `INCLUDE_SCREENSHOT=false` + `HISTORY_DROP_IMAGES_AFTER=0`. Perception is UI-tree text only. Prompt nudges agent toward `tap_by_id`. Per-step latency drops to ~600-900ms. Triggered manually or automatically under `.critical` thermal state.

---

## 5. Error handling

### 5.1 Model download
- No network → banner, retry.
- HF 404 → surface model ID.
- Interrupted → HTTP Range resume (max 3 attempts with backoff).
- Disk full → show needed free space.
- Corrupt zip (no `config.txt`) → re-download.
- HF 429 → honor `Retry-After`.

### 5.2 Voice capture
- Mic permission denied → block record, deep-link to Settings.
- Call interruption → auto-stop + toast.
- No audio (silence throughout) → warn, skip Whisper.
- Duration < `MIN_RECORDING_MS` → silent discard + haptic.
- Duration hit cap → auto-stop + haptic warn, still transcribe captured.

### 5.3 Whisper
- `cactusTranscribe` error → log `cactusGetLastError`, speak "transcription failed", abort.
- Empty transcript → toast, no agent run.

### 5.4 Gemma agent
- Corrupt weights → re-download.
- OOM → drop `HISTORY_MAX_TOKENS` to 1500, retry; still OOM → force B2.
- Malformed tool call → retry ≤ 2 with corrective system message; else abort.
- Action-repeat 3× or screenshot-unchanged 3× → `.stuck`.
- Context overflow → aggressive trim (drop all images, keep only `keepFirst`/`keepLast`).

### 5.5 Mac WDA proxy
- Unreachable → "Mac offline" banner, retry every 2s.
- Bonjour fail → fall back to cached URL; if that fails, require re-pair.
- 401 → clear token, trigger re-pair.
- Simulator not booted → user message with `xcrun simctl boot` instruction.
- WDA session dead → proxy auto-restarts once transparently.
- Action timeout (10s) → iPhone retries once, else `.error`.
- Off-screen coords → proxy 422 → error returned as tool result, agent replans.

### 5.6 Lifecycle
- Background / lock / force-quit → pause loop, destroy models; resume warm on foreground.
- Thermal `.serious` → pause. `.fair` → resume. `.critical` → abort, destroy Gemma.
- Low memory → switch to `.swap` residency.
- Battery < 10% → block new tasks with warning (override allowed).

### 5.7 AgentLoop
- Max steps → `.maxStepsExceeded`.
- Cancel → `Task.cancel()` checked before every LLM call and action.
- Wall-clock deadline (`AGENT_DEADLINE_SECONDS`) → `.timeout`.
- `ask_user` tool → pause, speak, mic-in, transcribe, resume.

### 5.8 Observability
- iPhone in-app debug view: per-step log with tool JSON, screenshot thumbnails, per-phase latencies.
- Mac proxy: `GET /healthz`, size-rotated JSON log.
- Trace-id = UUID per task, propagated via `X-Trace-Id` on every proxy call.

---

## 6. Testing strategy

### 6.1 Mac WDA Proxy (Python)
- Unit: mock `IOSController`, assert REST routes → correct mobile-use primitives.
- Integration: real iPhone 17 Pro simulator via `xcrun simctl`, screenshot-diff + UI-tree-diff assertions. Gated by `pytest -m simulator`.

### 6.2 iPhone — `ModelDownloader` (XCTest)
- `URLProtocol` stub for HF: happy path, resume via Range, 404, 429, corrupt zip, disk full.

### 6.3 iPhone — `VoiceCapture` (XCTest)
- Mock `AVAudioEngine`. Test duration cap, min-duration reject, RMS VAD auto-stop, Silero VAD path, permission denied.

### 6.4 iPhone — `CactusWhisper` (XCTest)
- Stub model file. Deterministic canned PCM → exact transcript. Empty PCM, error path, language detect.

### 6.5 iPhone — `CactusAgent` (XCTest)
- Stub Gemma. Deterministic golden outputs. Tool-call parser suite (valid + malformed + wrong-tool + off-schema). History trim policy assertions. `cactusDestroy` on background.

### 6.6 iPhone — `MacProxyClient` (XCTest)
- `URLProtocol` stub. Assert URL, bearer header, trace-id on every method. Bonjour discovery mock. 401 → re-pair trigger. 503 simulator-down surfaced.

### 6.7 iPhone — `AgentLoop` (XCTest)
- Fake agent + proxy. Golden tool-call sequence. Max-steps, stuck, action-repeat, malformed-retry, cancellation, `ask_user` pause/resume.

### 6.8 iPhone — `ModelManager` (XCTest)
- Lifecycle: background → destroy; foreground → init. Memory warning → `.swap`. Thermal transitions.

### 6.9 End-to-end smoke (nightly CI)
Two simulators: one under test (iPhone app), one as action target (Contacts installed). Inject canned PCM. Assert foreground app + field contents within 20s.

**CI host prerequisite:** runner must support two concurrently-booted iOS simulators (confirm with `xcrun simctl list` on the CI host before enabling this suite; default GitHub-hosted `macos-14` runners support this, but lower-tier M-series Mac minis may not).

### 6.10 Manual checklist (pre-merge, real hardware)
Real iPhone 17 Pro + Mac + simulator:
- [ ] Fresh pair (< 30s), model download (< 5 min on Wi-Fi).
- [ ] "open Calculator" within 10s.
- [ ] Hold > 30s auto-stops.
- [ ] Release at 200ms silently discarded.
- [ ] Multi-step "send Mom hi".
- [ ] Ambiguous "play music" → agent picks + speaks summary.
- [ ] Kill Mac proxy mid-task → banner + retry on restore.
- [ ] Background / lock mid-task → pause + warm resume.
- [ ] 10 tasks back-to-back → thermal pause at `.serious`, resume at `.fair`.
- [ ] Battery < 10% blocked with override.
- [ ] `ask_user` voice loop works.
- [ ] Memory warning (Instruments) → `.swap` residency.

### 6.11 Benchmarks (tracked, not gated)
Log to `benchmarks/ios-port-*.json`:
- Whisper ms per second of audio (p50/p95)
- Gemma first-token + throughput
- Per-step total latency
- Steps per task
- Task wall-clock
- Peak memory
- Battery drop per 10 tasks
- Thermal trajectory

Ship goal: ≤2× mobile-use + cloud baseline, zero cloud cost after first-run download.

---

## 7. Open questions / future work

- **Streaming Whisper.** v1 uses one-shot transcribe. `cactusStreamTranscribe*` APIs exist — swap in if partial-transcript UX is desired.
- **Custom vocabulary.** Support `custom_vocabulary` in Whisper options for user-specific terms (names, brands).
- **Real-device target.** Once dev entitlements + sideloaded WDA are in scope, the same proxy shape works against a dev-signed real iPhone target (not just simulator).
- **Android target.** Mac proxy already supports Android via mobile-use's ADB path. Just change `SIM_UDID` → ADB serial. No iPhone-side changes needed.
- **Multi-device fleet.** iPhone paired to > 1 Mac proxy — pick device at trigger time.
- **On-device tool-use fine-tuning.** `google/functiongemma-270m-it` (in Cactus registry) is a tool-calling fine-tune; could replace Gemma 4 E2B as a lighter option if vision turns out unnecessary in practice. Note: its `models.json` entry is **not** flagged `"apple": true`, so this swap needs confirmation that it runs on Apple NPU before committing.

---

## 8. Milestones

1. **M1 — Mac WDA proxy** wrapping mobile-use SDK. Tested against iPhone 17 Pro simulator. No iPhone work yet.
2. **M2 — iPhone skeleton**: SwiftUI shell, pairing, Bonjour discovery, MacProxyClient. Manual tool calls from debug view hit Mac and drive simulator.
3. **M3 — Cactus integration**: `ModelDownloader`, `CactusWhisper`, `CactusAgent` wiring. Voice record → transcript shown.
4. **M4 — AgentLoop v1**: ReAct with hierarchy + screenshot perception, 10-tool schema, history trim policy.
5. **M5 — Robustness**: error handling, lifecycle, thermal + memory policies, stuck detectors.
6. **M6 — E2E + benchmarks**: nightly CI smoke, manual test pass, bench logs.

Each milestone ends with a demo: record → action on simulator, live step log, benchmarks captured.
