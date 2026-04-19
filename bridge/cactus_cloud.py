"""Cloud VLM fallback — OpenRouter (GPT-5.4) with vision.

When SimpleSimController can't parse a goal, send screenshot + visible button list
to OpenRouter and get back a single action verb to execute.
"""
from __future__ import annotations

import base64
from typing import Any

import httpx

DEFAULT_BASE = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-5.4"

PROMPT_TEMPLATE = """You are a phone-control assistant. The user gave this voice command:

"{transcript}"

The current iOS Simulator screenshot is attached. Visible interactive elements (label = type, with optional value):

{button_list}

Pick ONE action verb that progresses toward the user's goal. Output ONLY the verb on a single line.
Allowed action verbs (use exact phrasing):
- open <app name>
- tap <visible text>
- type <text>            (auto-submits with Enter)
- write <text>           (no Enter)
- back / forward / home / reload / new tab / close tab / address bar
- scroll up / scroll down / scroll left / scroll right / page up / page down
- press <key>            (return, escape, tab, etc.)
- screenshot
- search for <query>     (composite: opens Safari, searches)
- directions to <place>  (opens Maps with directions)

If the goal is already done, output: done

Respond with EXACTLY one verb line, nothing else:"""


async def cloud_action(
    transcript: str,
    screenshot_path: str,
    visible_elements: list[str],
    api_key: str,
    *,
    base: str = DEFAULT_BASE,
    model: str = DEFAULT_MODEL,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    """Returns {"verb": str, "raw": str, "ok": bool, "error": str|None}."""
    if not api_key:
        return {"verb": "", "raw": "", "ok": False, "error": "no api key"}

    with open(screenshot_path, "rb") as f:
        img_bytes = f.read()
    img_b64 = base64.b64encode(img_bytes).decode("ascii")

    button_list = "\n".join(f"- {e}" for e in visible_elements[:40]) or "(none)"
    prompt = PROMPT_TEMPLATE.format(transcript=transcript, button_list=button_list)

    payload = {
        "model": model,
        "max_tokens": 80,
        "temperature": 0.1,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{img_b64}"},
                    },
                ],
            }
        ],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/wooly",
        "X-Title": "wooly-pi-engine",
    }

    async with httpx.AsyncClient(timeout=timeout_s) as client:
        try:
            r = await client.post(f"{base}/chat/completions", json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()
        except httpx.HTTPStatusError as e:
            return {"verb": "", "raw": e.response.text[:300], "ok": False, "error": f"http {e.response.status_code}"}
        except Exception as e:
            return {"verb": "", "raw": "", "ok": False, "error": repr(e)}

    try:
        raw = data["choices"][0]["message"]["content"] or ""
    except Exception:
        raw = str(data)[:300]
    raw = raw.strip()

    verb = ""
    for line in raw.splitlines():
        s = line.strip().lstrip("-•*").strip().strip("`")
        if s and not s.lower().startswith(("answer", "verb", "action")):
            verb = s
            break
    return {"verb": verb, "raw": raw, "ok": bool(verb), "error": None}
