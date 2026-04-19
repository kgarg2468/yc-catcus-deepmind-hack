import asyncio
import json
import logging
import re
import resource
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from pi_engine import config
from pi_engine.cactus_router import CactusRouter
from pi_engine.forwarder import MacForwarder
from pi_engine.whisper_router import WhisperRouter

_FUNCTION_RE = re.compile(r"<function=(\w+)>(.*?)</function>", re.DOTALL)
_PARAM_RE = re.compile(r"<parameter=(\w+)>(.*?)</parameter>", re.DOTALL)


def _parse_xml_tool_calls(text: str) -> list[dict[str, Any]]:
    """Qwen models emit either <tool_call><function=...> or bare <function=...>.
    We match the inner <function=...> directly (works for both wrapped and unwrapped)."""
    out: list[dict[str, Any]] = []
    for fn, body in _FUNCTION_RE.findall(text):
        args = {k: v.strip() for k, v in _PARAM_RE.findall(body)}
        out.append({"name": fn, "arguments": args})
    return out

log = logging.getLogger("pi-engine")

_router: CactusRouter | None = None
_whisper: WhisperRouter | None = None
_forwarder: MacForwarder | None = None
_model_lock = asyncio.Lock()
_whisper_lock = asyncio.Lock()
_settings = config.load()
_boot_t = time.time()


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _router, _whisper
    log.info("loading cactus model=%s", _settings.cactus_model)
    t0 = time.time()
    _router = await asyncio.to_thread(
        CactusRouter, _settings.cactus_python_dir, _settings.cactus_model
    )
    log.info("cactus loaded in %.1fs", time.time() - t0)

    log.info("loading whisper model=%s", _settings.whisper_model)
    t0 = time.time()
    _whisper = await asyncio.to_thread(
        WhisperRouter, _settings.cactus_python_dir, _settings.whisper_model
    )
    log.info("whisper loaded in %.1fs", time.time() - t0)

    global _forwarder
    _forwarder = MacForwarder(
        url=_settings.mac_receiver_url,
        bearer=_settings.mac_receiver_key,
        timeout_s=_settings.mac_receiver_timeout_s,
    )
    log.info("forwarder", enabled=_forwarder.enabled, url=_settings.mac_receiver_url or "(none)")

    try:
        yield
    finally:
        if _router is not None:
            _router.destroy()
        if _whisper is not None:
            _whisper.destroy()


app = FastAPI(title="wooly pi-engine", lifespan=lifespan)


def require_bearer(request: Request) -> None:
    expected = _settings.shared_key
    if not expected or expected == "changeme":
        return
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer ") or auth[len("Bearer "):] != expected:
        raise HTTPException(status_code=401, detail="invalid bearer")


class IntentRequest(BaseModel):
    transcript: str
    tools: list[dict[str, Any]] = Field(default_factory=list)
    options: dict[str, Any] = Field(default_factory=dict)
    use_llm: bool | None = None  # None = auto: passthrough if single tool, LLM if multiple


class IntentResponse(BaseModel):
    transcript: str
    function_calls: list[dict[str, Any]]
    response: str
    confidence: float | None = None
    cloud_handoff: bool = False
    used_cloud: bool = False
    latency_ms: int


@app.get("/v1/healthz")
async def healthz() -> dict[str, Any]:
    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    ready = _router is not None and _whisper is not None
    return {
        "status": "ok" if ready else "loading",
        "model": _settings.cactus_model,
        "whisper": _settings.whisper_model,
        "uptime_s": int(time.time() - _boot_t),
        "rss_mb": int(rss_mb),
    }


class AudioIntentResponse(BaseModel):
    transcript: str
    function_calls: list[dict[str, Any]]
    response: str
    confidence: float | None = None
    used_cloud: bool = False
    transcribe_ms: int
    intent_ms: int
    total_ms: int
    forwarded: bool = False
    mac_result: dict[str, Any] | None = None
    forward_ms: int = 0


@app.post("/v1/audio/intent", response_model=AudioIntentResponse, dependencies=[Depends(require_bearer)])
async def audio_intent(
    audio: UploadFile = File(..., description="WAV file, 16 kHz mono PCM preferred"),
    tools: str = Form("[]", description="JSON array of tool definitions"),
    use_llm: str = Form("auto", description="'auto' | 'true' | 'false'"),
) -> AudioIntentResponse:
    if _whisper is None or _router is None:
        raise HTTPException(status_code=503, detail="models not loaded")

    try:
        tools_list = json.loads(tools)
        if not isinstance(tools_list, list):
            raise ValueError
    except Exception:
        raise HTTPException(status_code=400, detail="tools must be a JSON array")

    wav_bytes = await audio.read()
    if not wav_bytes:
        raise HTTPException(status_code=400, detail="empty audio upload")
    log.info("audio received", size=len(wav_bytes), header=wav_bytes[:32].hex())
    # snapshot last upload for debugging
    try:
        with open("/tmp/last_upload.wav", "wb") as f:
            f.write(wav_bytes)
    except Exception:
        pass

    t_total = time.time()

    # 1. Transcribe
    if _whisper_lock.locked():
        raise HTTPException(status_code=429, detail="whisper busy")
    t0 = time.time()
    async with _whisper_lock:
        stt = await asyncio.to_thread(_whisper.transcribe_wav_bytes, wav_bytes, {})
    transcribe_ms = int((time.time() - t0) * 1000)
    transcript = (stt.get("response") or "").strip()
    # Strip Whisper meta-tokens like <|nn|>, <|la|>, <|en|>, etc. from anywhere in the transcript.
    import re as _re
    transcript = _re.sub(r"<\|[a-z\-]{2,8}\|>", "", transcript).strip()
    if not transcript:
        return AudioIntentResponse(
            transcript="",
            function_calls=[],
            response="(empty transcript)",
            confidence=stt.get("confidence"),
            used_cloud=False,
            transcribe_ms=transcribe_ms,
            intent_ms=0,
            total_ms=int((time.time() - t_total) * 1000),
        )

    # 2. Intent (passthrough or LLM)
    use_llm_flag: bool | None
    if use_llm == "auto":
        use_llm_flag = None
    elif use_llm == "true":
        use_llm_flag = True
    elif use_llm == "false":
        use_llm_flag = False
    else:
        raise HTTPException(status_code=400, detail="use_llm must be auto|true|false")

    intent_req = IntentRequest(transcript=transcript, tools=tools_list, use_llm=use_llm_flag)
    t0 = time.time()
    intent_resp = await intent(intent_req)
    intent_ms = int((time.time() - t0) * 1000)

    # 3. Optionally forward to Mac receiver
    forwarded = False
    mac_result: dict[str, Any] | None = None
    forward_ms = 0
    if _forwarder is not None and _forwarder.enabled:
        fc = intent_resp.function_calls[0] if intent_resp.function_calls else None
        # Prefer goal extraction from tool args; fall back to raw transcript
        forward_goal = None
        if fc:
            args = fc.get("arguments") or {}
            forward_goal = args.get("goal") if isinstance(args, dict) else None
        if not forward_goal:
            forward_goal = transcript
        t0 = time.time()
        try:
            mac_result = await _forwarder.execute(goal=forward_goal)
            forwarded = True
        except Exception as e:
            log.error("forward failed", error=repr(e))
            mac_result = {"error": repr(e)}
        forward_ms = int((time.time() - t0) * 1000)

    return AudioIntentResponse(
        transcript=transcript,
        function_calls=intent_resp.function_calls,
        response=intent_resp.response,
        confidence=intent_resp.confidence,
        used_cloud=False,
        transcribe_ms=transcribe_ms,
        intent_ms=intent_ms,
        total_ms=int((time.time() - t_total) * 1000),
        forwarded=forwarded,
        mac_result=mac_result,
        forward_ms=forward_ms,
    )


def _passthrough_call(transcript: str, tool: dict[str, Any]) -> dict[str, Any] | None:
    """If the single provided tool has one required string parameter, fill it with the transcript."""
    fn = tool.get("function") or tool
    name = fn.get("name")
    params = (fn.get("parameters") or {}).get("properties") or {}
    required = (fn.get("parameters") or {}).get("required") or []
    if not name or len(required) != 1:
        return None
    arg_name = required[0]
    if params.get(arg_name, {}).get("type") != "string":
        return None
    return {"name": name, "arguments": {arg_name: transcript}}


@app.post("/v1/intent", response_model=IntentResponse, dependencies=[Depends(require_bearer)])
async def intent(req: IntentRequest) -> IntentResponse:
    if _router is None:
        raise HTTPException(status_code=503, detail="model not loaded")

    use_llm = req.use_llm if req.use_llm is not None else len(req.tools) > 1

    if not use_llm and len(req.tools) == 1:
        call = _passthrough_call(req.transcript, req.tools[0])
        if call is not None:
            return IntentResponse(
                transcript=req.transcript,
                function_calls=[call],
                response="",
                confidence=1.0,
                cloud_handoff=False,
                used_cloud=False,
                latency_ms=0,
            )

    if _model_lock.locked():
        raise HTTPException(status_code=429, detail="model busy")

    options = {"max_tokens": _settings.max_tokens, "temperature": _settings.temperature, **req.options}

    t0 = time.time()
    async with _model_lock:
        result = await asyncio.to_thread(
            _router.complete,
            transcript=req.transcript,
            tools=req.tools,
            options=options,
        )
    latency_ms = int((time.time() - t0) * 1000)

    cloud = bool(result.get("cloud_handoff"))
    if cloud:
        log.warning("cloud_handoff requested but no provider stubbed in v1; returning local result")
        raise HTTPException(status_code=503, detail="cloud_handoff requested, no provider configured")

    function_calls = result.get("function_calls") or []
    response_text = result.get("response") or ""
    if not function_calls and "<function=" in response_text:
        function_calls = _parse_xml_tool_calls(response_text)

    return IntentResponse(
        transcript=req.transcript,
        function_calls=function_calls,
        response=response_text,
        confidence=result.get("confidence"),
        cloud_handoff=cloud,
        used_cloud=False,
        latency_ms=latency_ms,
    )
