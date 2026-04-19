# wooly

Pocket side-button voice → on-device Cactus tool-call → direct Mac execution. No cloud LLM, no Ollama, no mobile-use.

## Flow

```
[Pocket button] ──audio──▶ production.heypocketai.com
                                │ webhook: transcription.completed
                                ▼
          ┌────────────────────────────────────────┐
          │  Mac bridge (FastAPI :8787)            │
          │  1. verify HMAC, dedupe recording_id   │
          │  2. Cactus (local) emits tool call     │
          │  3. SQLite intent queue                │
          │  4. executors.py runs shell/URL/osa    │
          │     open -a / spotify: / osascript...  │
          └────────────────────────────────────────┘
```

## Tools

| tool | macOS backend |
|---|---|
| `open_app(name)` | `open -a <name>` |
| `play_music(query, app)` | `spotify:search:...` / Apple Music URL scheme |
| `set_timer(minutes)` | Reminders.app via AppleScript |
| `create_note(body)` | Notes.app via AppleScript |
| `search_web(query)` | `open https://google.com/search?q=...` |
| `send_message(contact, body, app)` | Messages.app via AppleScript (iMessage); WhatsApp Web for others |

Unresolved transcripts (no matching tool) surface as a macOS notification.

## Quickstart

```bash
# Build Cactus FFI + install Python bindings (one-time)
cd cactus && source ./setup && cactus build --python
cd ..

# Wire up bridge deps
uv sync

# Download a tools-capable model (Qwen3 0.6B is default; swap via CACTUS_MODEL)
cd cactus && source venv/bin/activate && cactus download Qwen/Qwen3-0.6B
cd ..

# Configure
cp .env.example .env
# edit POCKET_WEBHOOK_SECRET

# Run
./scripts/dev.sh
```

Expose to Pocket:

```bash
cloudflared tunnel --url http://localhost:8787
```

Paste the `*.trycloudflare.com` URL into Pocket → Settings → Integrations → Add Webhook. Subscribe to `transcription.completed`, paste the same secret.

## Test without Pocket

```bash
./scripts/smoke.sh "set a 5 minute timer"
./scripts/smoke.sh "open Spotify and play Frank Ocean"
./scripts/smoke.sh "search the web for pocket webhook docs"
```

Runs Cactus against real weights and executes the resulting intent on your Mac.

## Layers

- **Cactus** — on-device inference engine. Qwen3-0.6B runs in ~500ms on Apple CPU. Emits structured `function_calls` via `tools_json`.
- **executors.py** — direct Mac exec. No LLM in the loop. Deterministic shell calls.
- **queue.py** — SQLite idempotency (`(recording_id, event)`) + durable intent queue.

## Mobile (future)

Cactus has Android (Kotlin) + iOS (Swift) bindings. A companion app would mirror `executors.py` using iOS URL schemes / Apple Shortcuts (iOS) or Accessibility Service (Android). Out of scope for v1.

## Known limits (v1)

- Pocket retries 3× with 1-30s backoff, 30s timeout. Bridge down >~90s → event dropped. v2: MCP polling reconciliation.
- WhatsApp / non-iMessage messaging opens WhatsApp Web rather than auto-sending.
- Games / apps without URL schemes or AppleScript support are out of reach.
- Cactus Metal acceleration ships May 2026; today = CPU + Apple NPU only.
