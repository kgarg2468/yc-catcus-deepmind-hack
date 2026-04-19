# wooly

CLI text → on-device Cactus → mobile-use phone automation. No cloud LLM. Cactus serves as an OpenAI-compatible backend for mobile-use's planner so the whole loop runs on the Mac.

## Flow

```
 $ wooly "open Safari and search for pizza"
      │
      ▼
 ┌──────────────────────────────────────────────┐
 │  CLI (bridge.cli)                            │
 │   1. load Cactus (Qwen3-0.6B, ~500ms)        │
 │   2. start OpenAI shim on 127.0.0.1:8787/v1  │
 │   3. init mobile-use Agent against iOS sim   │
 │   4. agent.run_task(goal=<your text>)        │
 └──────────────────────┬───────────────────────┘
                        │ 7 planner roles each call the shim
                        ▼
             Cactus ←→ shim ←→ mobile-use ──▶ idb ──▶ iPhone sim
```

## Quickstart

```bash
# one-time
cd cactus && source ./setup && cactus build --python
cd cactus && source venv/bin/activate && cactus download Qwen/Qwen3-0.6B
cd ..
uv sync

# boot a phone (iOS)
xcrun simctl boot "iPhone 17 Pro"
open -a Simulator
brew install idb-companion

# configure
cp .env.example .env
# edit MOBILE_USE_SIMULATOR_NAME / MOBILE_USE_TARGET if needed

# run
uv run wooly "open Safari"
uv run wooly                            # REPL
```

## Config

All knobs via `.env`:

| var | default | purpose |
|---|---|---|
| `CACTUS_MODEL` | `Qwen/Qwen3-0.6B` | model served by the shim |
| `MOBILE_USE_TARGET` | `ios-sim` | `ios-sim` / `android-usb` / `android-emu` |
| `MOBILE_USE_SIMULATOR_NAME` | `iPhone 17 Pro` | iOS sim only |
| `MOBILE_USE_ANDROID_SERIAL` | `""` | ADB serial for android |
| `SHIM_HOST` / `SHIM_PORT` | `127.0.0.1` / `8787` | local OpenAI-compat endpoint |

## Layers

- **bridge/cactus_router.py** — loads the Cactus model, exposes `complete(messages, tools, options)`.
- **bridge/openai_shim.py** — FastAPI app with `/v1/models` + `/v1/chat/completions`. Translates OpenAI requests → `cactus_complete` → OpenAI responses (incl. `tool_calls`). No streaming.
- **bridge/mobile_use_adapter.py** — wraps `minitap.mobile_use.sdk.Agent` with an `LLMConfig` that points every role at `provider=openai model=cactus`.
- **bridge/agent_thoughts.py** — forwards `minitap.mobile_use.*` stdlib log records into structlog for unified tracing.
- **bridge/cli.py** — argparse entry. Boots Cactus → shim → Agent, then one-shot or REPL.

## Tests

```bash
uv run pytest -q
```

17 tests covering shim (models/chat/tools/flatten/no-stream), agent_thoughts, and tool schema registry.

## Known limits (v1)

- Qwen3-0.6B is tiny. For multi-screen flows (contacts, deep searches), a 2-4B model is more reliable. Swap via `CACTUS_MODEL` once you have ~5 GB free disk.
- iOS physical devices are blocked by Apple (mobile-use supports simulator only).
- No streaming on the shim; mobile-use waits for full completions.
- Cactus Metal acceleration ships May 2026; today CPU + Apple NPU only.

## Mobile (future)

Cactus has Android (Kotlin) and iOS (Swift) bindings. A companion app on the phone would skip the Mac entirely — run Cactus natively and drive UI via Accessibility API (Android) or URL schemes / Shortcuts (iOS). Out of scope for v1.
