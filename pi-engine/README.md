# pi-engine

Pi-side of Wooly. Runs on Raspberry Pi 4 (DietPi/Bookworm aarch64).

Owns: audio → transcript (Whisper) → intent JSON (Qwen3.5-0.8B via Cactus) → forward to Mac.

## Layout

```
pi-engine/
├── server.py            # FastAPI: /v1/audio/intent, /v1/healthz  (Phase 1-2)
├── cactus_router.py     # wraps cactus_complete            (Phase 1)
├── whisper_router.py    # wraps Cactus WhisperModel        (Phase 2)
├── forwarder.py         # POST intent → Mac receiver       (Phase 4)
├── config.py            # env-driven settings              (Phase 1)
├── deploy/
│   ├── wooly-pi.service # systemd unit
│   └── install.sh       # one-shot installer
├── tests/
└── notes/               # logs, build outputs, decisions
```

## Pi runtime layout

```
/opt/wooly/
├── cactus/              # cactus repo + venv
│   └── venv/            # Python venv with built FFI module
├── pi-engine/           # this dir, rsynced from Mac
└── models/              # Qwen3.5-0.8B + whisper-tiny weights
```

## Phase 0 status

See `notes/phase0.md`.
