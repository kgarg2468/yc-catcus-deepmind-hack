import json
import sys
from pathlib import Path
from typing import Any

INTENT_SYSTEM = (
    "You are an on-device voice-intent router. Given a spoken transcript, "
    "pick exactly one tool from the provided functions and emit the call with "
    "the correct arguments. If nothing fits, reply with plain text only and no "
    "function call. Never invent tools."
)


def _ensure_cactus_importable(cactus_python_dir: Path) -> None:
    p = str(cactus_python_dir.resolve())
    if p not in sys.path:
        sys.path.insert(0, p)


class CactusRouter:
    def __init__(self, cactus_python_dir: Path, model_name: str):
        _ensure_cactus_importable(cactus_python_dir)
        from src.downloads import ensure_model  # type: ignore[import-not-found]
        from src.cactus import cactus_init  # type: ignore[import-not-found]

        weights = ensure_model(model_name)
        self._model = cactus_init(str(weights), None, True)
        self._model_name = model_name

    def complete(
        self,
        transcript: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        messages: list[dict[str, str]] | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[list[dict[str, Any]], str]:
        """Return (function_calls, free_text_response).

        Either `messages` is passed directly (chat-completion mode) or `transcript`
        is passed and a default INTENT_SYSTEM prompt is used (intent-router mode).
        """
        from src.cactus import cactus_complete  # type: ignore[import-not-found]

        if messages is None:
            if transcript is None:
                raise ValueError("complete() needs either messages or transcript")
            messages = [
                {"role": "system", "content": INTENT_SYSTEM},
                {"role": "user", "content": transcript},
            ]
        opts = dict(options or {})
        opts.setdefault("max_tokens", 256)
        opts.setdefault("temperature", 0.2)

        raw = cactus_complete(
            self._model,
            json.dumps(messages),
            json.dumps(opts),
            json.dumps(tools or []),
            None,
            None,
        )
        result = json.loads(raw) if isinstance(raw, str) else raw
        calls = result.get("function_calls") or []
        text = result.get("response") or ""
        return calls, text

    def destroy(self) -> None:
        from src.cactus import cactus_destroy  # type: ignore[import-not-found]

        try:
            cactus_destroy(self._model)
        except Exception:
            pass
