import io
import json
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any


def _normalize_wav(wav_bytes: bytes) -> bytes:
    """Strip non-standard chunks (iOS JUNK / FLLR alignment chunks).
    Python's stdlib wave module misreads FLLR as data — manually parse RIFF chunks instead.
    Returns canonical WAV: RIFF / fmt / data only.
    """
    import struct
    if len(wav_bytes) < 44 or wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        return wav_bytes
    pos = 12
    fmt_chunk: bytes | None = None
    data_payload: bytes | None = None
    while pos + 8 <= len(wav_bytes):
        chunk_id = wav_bytes[pos:pos + 4]
        chunk_size = struct.unpack("<I", wav_bytes[pos + 4:pos + 8])[0]
        body = wav_bytes[pos + 8:pos + 8 + chunk_size]
        if chunk_id == b"fmt ":
            fmt_chunk = body
        elif chunk_id == b"data":
            data_payload = body
            break  # don't read past data
        pos += 8 + chunk_size + (chunk_size % 2)  # word-align
    if fmt_chunk is None or data_payload is None:
        return wav_bytes
    fmt_full = b"fmt " + struct.pack("<I", len(fmt_chunk)) + fmt_chunk
    data_full = b"data" + struct.pack("<I", len(data_payload)) + data_payload
    body = b"WAVE" + fmt_full + data_full
    riff = b"RIFF" + struct.pack("<I", len(body)) + body
    return riff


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

        normalized = _normalize_wav(wav_bytes)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(normalized)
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
