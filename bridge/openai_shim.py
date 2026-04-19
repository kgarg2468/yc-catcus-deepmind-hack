"""OpenAI-compatible chat completions endpoint backed by a local Cactus model.

mobile-use (and any other langchain-openai consumer) can point
OPENAI_BASE_URL=http://127.0.0.1:<port>/v1 here and get Cactus inference instead
of a cloud LLM. No cloud round-trip, no Ollama in between.

Spec we emit: https://platform.openai.com/docs/api-reference/chat/create
Subset implemented: messages, tools, tool_choice, temperature, max_tokens.
Streaming is not implemented (non-stream only).
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from bridge.cactus_router import CactusRouter

log = structlog.get_logger()


def build_app(router: CactusRouter, served_model_name: str = "cactus") -> FastAPI:
    app = FastAPI(title="wooly-cactus-openai-shim")

    @app.get("/v1/models")
    async def models() -> dict:
        return {
            "object": "list",
            "data": [{"id": served_model_name, "object": "model", "owned_by": "cactus"}],
        }

    @app.post("/v1/chat/completions")
    async def chat_completions(req: Request):
        payload = await req.json()
        if payload.get("stream"):
            return JSONResponse(
                {"error": {"message": "streaming not supported by cactus shim"}},
                status_code=400,
            )

        messages = payload.get("messages") or []
        tools = payload.get("tools")
        cactus_messages = [
            {"role": m.get("role", "user"), "content": _flatten_content(m.get("content"))}
            for m in messages
            if m.get("role") != "tool"
        ]

        calls, text = router.complete(
            transcript=None,
            tools=tools or [],
            messages=cactus_messages,
            options={
                "max_tokens": payload.get("max_tokens") or 512,
                "temperature": payload.get("temperature", 0.2),
            },
        )

        response_id = f"chatcmpl-{uuid.uuid4().hex[:16]}"
        created = int(time.time())
        tool_calls = _cactus_calls_to_openai(calls)
        finish_reason = "tool_calls" if tool_calls else "stop"

        body: dict[str, Any] = {
            "id": response_id,
            "object": "chat.completion",
            "created": created,
            "model": payload.get("model") or served_model_name,
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": text or None,
                        **({"tool_calls": tool_calls} if tool_calls else {}),
                    },
                    "finish_reason": finish_reason,
                }
            ],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }
        log.info("shim.chat.completion", n_calls=len(tool_calls), preview=(text or "")[:80])
        return body

    return app


def _flatten_content(content: Any) -> str:
    """OpenAI content can be a list of parts (text+image). Cactus needs a string for
    now; coerce by joining text parts and dropping non-text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out: list[str] = []
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                out.append(str(part.get("text", "")))
        return "\n".join(out)
    return str(content)


def _cactus_calls_to_openai(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for call in calls:
        name = call.get("name") or call.get("function", {}).get("name")
        args = call.get("arguments") or call.get("function", {}).get("arguments") or {}
        if not isinstance(args, str):
            args = json.dumps(args)
        out.append(
            {
                "id": f"call_{uuid.uuid4().hex[:16]}",
                "type": "function",
                "function": {"name": name, "arguments": args},
            }
        )
    return out
