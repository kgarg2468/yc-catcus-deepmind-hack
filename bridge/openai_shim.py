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
from fastapi.responses import JSONResponse, StreamingResponse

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
        wants_stream = bool(payload.pop("stream", None))
        log.info("shim.req", tool_choice=payload.get("tool_choice"), n_tools=len(payload.get("tools") or []), response_format=payload.get("response_format"), stream=wants_stream)
        messages = payload.get("messages") or []
        tools = payload.get("tools")
        cactus_messages = [
            {"role": m.get("role", "user"), "content": _flatten_content(m.get("content"))}
            for m in messages
            if m.get("role") != "tool"
        ]

        # Coerce small models to emit JSON matching the requested schema.
        # langchain's with_structured_output sends response_format={type:json_schema, json_schema:{schema,...}}
        # Cactus has no constrained decoding — inject schema + concrete example into system prompt.
        rf = payload.get("response_format") or {}
        if rf.get("type") == "json_schema":
            js = rf.get("json_schema") or {}
            schema = js.get("schema")
            schema_name = js.get("name") or "Output"
            if schema:
                example = _example_from_schema(schema, schema)
                instruction = (
                    f"\n\nIMPORTANT: You MUST respond with one JSON object of type {schema_name}. "
                    "No prose. No markdown fences. No explanation. Only raw JSON. "
                    f"Required top-level keys: {sorted((schema.get('properties') or {}).keys())}. "
                    f"Example shape: {json.dumps(example)}\n"
                    "Respond now with ONLY the JSON object:"
                )
                # Append the schema instruction to the LAST user message (most recent context wins
                # for small models that easily forget early system prompts).
                if cactus_messages and cactus_messages[-1]["role"] == "user":
                    cactus_messages[-1]["content"] += instruction
                else:
                    cactus_messages.append({"role": "user", "content": instruction.lstrip()})

        calls, text = router.complete(
            transcript=None,
            tools=tools or [],
            messages=cactus_messages,
            options={
                "max_tokens": payload.get("max_tokens") or 512,
                "temperature": payload.get("temperature", 0.2),
            },
        )

        # Cactus often wraps responses in ```json ... ``` fences which break
        # langchain's structured-output / json_mode parsers. Strip unconditionally
        # when the response is fenced — safe because no caller wants the literal fence.
        if text and text.lstrip().startswith("```"):
            text = _strip_md_fence(text)

        # If client asked for a JSON schema, post-process the model output to
        # coerce common small-model mistakes (null where array required, etc.)
        if rf.get("type") == "json_schema" and text:
            schema_def = (rf.get("json_schema") or {}).get("schema")
            if schema_def:
                text = _coerce_to_schema(text, schema_def)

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
        log.info("shim.chat.completion", n_calls=len(tool_calls), preview=(text or "")[:80], stream=wants_stream)

        if wants_stream:
            return StreamingResponse(
                _stream_sse(body, response_id, created, payload.get("model") or served_model_name, text, tool_calls, finish_reason),
                media_type="text/event-stream",
            )
        return body

    return app


async def _stream_sse(
    body: dict[str, Any],
    response_id: str,
    created: int,
    model: str,
    text: str | None,
    tool_calls: list[dict[str, Any]],
    finish_reason: str,
):
    """Emit OpenAI SSE chunks. We don't actually stream tokens — emit one delta with
    the full content (or tool_calls), then a final stop chunk."""
    base = {"id": response_id, "object": "chat.completion.chunk", "created": created, "model": model}

    # First chunk: role
    first = {**base, "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}]}
    yield f"data: {json.dumps(first)}\n\n"

    # Content chunk
    if tool_calls:
        delta_chunks: list[dict[str, Any]] = []
        for i, tc in enumerate(tool_calls):
            delta_chunks.append({
                "index": i,
                "id": tc["id"],
                "type": "function",
                "function": {"name": tc["function"]["name"], "arguments": tc["function"]["arguments"]},
            })
        chunk = {**base, "choices": [{"index": 0, "delta": {"tool_calls": delta_chunks}, "finish_reason": None}]}
        yield f"data: {json.dumps(chunk)}\n\n"
    elif text:
        chunk = {**base, "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}]}
        yield f"data: {json.dumps(chunk)}\n\n"

    # Final chunk: finish_reason
    final = {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}]}
    yield f"data: {json.dumps(final)}\n\n"
    yield "data: [DONE]\n\n"


def _coerce_to_schema(text: str, schema: dict[str, Any]) -> str:
    """Best-effort fix small-model schema mistakes: null in array field -> [], missing required keys."""
    try:
        obj = json.loads(text)
    except Exception:
        return text  # not JSON, let downstream fail
    if not isinstance(obj, dict):
        return text
    props = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    for k, sub in props.items():
        sub_type = sub.get("type")
        if sub_type == "array":
            if obj.get(k) is None:
                obj[k] = []
        elif sub_type == "object":
            if obj.get(k) is None and k in required:
                obj[k] = {}
    # add missing required keys with sane defaults
    for k in required:
        if k not in obj:
            sub = props.get(k, {})
            t = sub.get("type")
            obj[k] = [] if t == "array" else ({} if t == "object" else None)
    return json.dumps(obj)


def _example_from_schema(node: Any, root: Any) -> Any:
    """Generate a minimal example value for a JSON schema node. Resolves $ref against root."""
    if not isinstance(node, dict):
        return None
    if "$ref" in node:
        ref = node["$ref"]
        if ref.startswith("#/$defs/"):
            name = ref.split("/")[-1]
            target = (root.get("$defs") or {}).get(name) or {}
            return _example_from_schema(target, root)
        return None
    t = node.get("type")
    if t == "object":
        out: dict[str, Any] = {}
        for k, sub in (node.get("properties") or {}).items():
            out[k] = _example_from_schema(sub, root)
        return out
    if t == "array":
        items = node.get("items") or {}
        return [_example_from_schema(items, root)]
    if t == "string":
        return "..."
    if t == "integer":
        return 0
    if t == "number":
        return 0.0
    if t == "boolean":
        return False
    if "enum" in node and node["enum"]:
        return node["enum"][0]
    return None


def _strip_md_fence(s: str) -> str:
    """Strip leading/trailing ```json``` fences (and stray surrounding whitespace)."""
    s = s.strip()
    if s.startswith("```"):
        # drop opening fence (with optional language tag) up to first newline
        nl = s.find("\n")
        if nl != -1:
            s = s[nl + 1:]
        else:
            s = s[3:]
    if s.endswith("```"):
        s = s[:-3]
    return s.strip()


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
