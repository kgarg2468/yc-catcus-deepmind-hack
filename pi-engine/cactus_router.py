import json
import sys
from pathlib import Path
from typing import Any

INTENT_SYSTEM = (
    "You convert spoken commands to tool calls. You always emit exactly one tool call. "
    "Examples:\n"
    "User: open the camera\n"
    "<tool_call>\n<function=run_mobile_use_goal>\n<parameter=goal>\nopen the camera\n</parameter>\n</function>\n</tool_call>\n"
    "User: text mom hi\n"
    "<tool_call>\n<function=run_mobile_use_goal>\n<parameter=goal>\ntext mom hi\n</parameter>\n</function>\n</tool_call>"
)


def _ensure_cactus_importable(cactus_python_dir: Path) -> None:
    p = str(cactus_python_dir.resolve())
    if p not in sys.path:
        sys.path.insert(0, p)


class CactusRouter:
    def __init__(self, cactus_python_dir: Path, model_name: str) -> None:
        _ensure_cactus_importable(cactus_python_dir)
        from src.downloads import ensure_model
        from src.cactus import cactus_init

        weights = ensure_model(model_name)
        self._model = cactus_init(str(weights), None, True)
        self._model_name = model_name

    def complete(
        self,
        transcript: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        messages: list[dict[str, str]] | None = None,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from src.cactus import cactus_complete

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
        return json.loads(raw) if isinstance(raw, str) else raw

    def destroy(self) -> None:
        from src.cactus import cactus_destroy

        try:
            cactus_destroy(self._model)
        except Exception:
            pass
