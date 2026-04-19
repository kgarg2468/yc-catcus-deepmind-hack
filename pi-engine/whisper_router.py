import json
import sys
import tempfile
from pathlib import Path
from typing import Any


def _ensure_cactus_importable(cactus_python_dir: Path) -> None:
    p = str(cactus_python_dir.resolve())
    if p not in sys.path:
        sys.path.insert(0, p)


class WhisperRouter:
    def __init__(self, cactus_python_dir: Path, model_name: str = "openai/whisper-tiny") -> None:
        _ensure_cactus_importable(cactus_python_dir)
        from src.downloads import ensure_model
        from src.cactus import cactus_init

        weights = ensure_model(model_name)
        self._model = cactus_init(str(weights), None, True)
        self._model_name = model_name

    def transcribe_wav_bytes(self, wav_bytes: bytes, options: dict[str, Any] | None = None) -> dict[str, Any]:
        """Write to a temp WAV file and transcribe. Caller passes a complete WAV (header + PCM)."""
        from src.cactus import cactus_transcribe

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(wav_bytes)
            wav_path = f.name
        try:
            raw = cactus_transcribe(
                self._model,
                wav_path,
                "",
                json.dumps(options or {}),
                None,
                None,
            )
            result = json.loads(raw) if isinstance(raw, str) else raw
            return result
        finally:
            try:
                Path(wav_path).unlink()
            except OSError:
                pass

    def destroy(self) -> None:
        from src.cactus import cactus_destroy

        try:
            cactus_destroy(self._model)
        except Exception:
            pass
