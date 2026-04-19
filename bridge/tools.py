from typing import Any, Callable

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open an app on the phone by name.",
            "parameters": {
                "type": "object",
                "required": ["name"],
                "properties": {"name": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_message",
            "description": "Send a text message via Messages or WhatsApp.",
            "parameters": {
                "type": "object",
                "required": ["contact", "body"],
                "properties": {
                    "app": {"type": "string", "enum": ["Messages", "WhatsApp"], "default": "Messages"},
                    "contact": {"type": "string"},
                    "body": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "play_music",
            "description": "Play music by query in a streaming app.",
            "parameters": {
                "type": "object",
                "required": ["query"],
                "properties": {
                    "query": {"type": "string"},
                    "app": {"type": "string", "enum": ["Spotify", "Apple Music"], "default": "Spotify"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_timer",
            "description": "Start a timer for N minutes.",
            "parameters": {
                "type": "object",
                "required": ["minutes"],
                "properties": {"minutes": {"type": "integer", "minimum": 1}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_note",
            "description": "Create a note in the default notes app.",
            "parameters": {
                "type": "object",
                "required": ["body"],
                "properties": {"body": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_web",
            "description": "Search the web using the default browser.",
            "parameters": {
                "type": "object",
                "required": ["query"],
                "properties": {"query": {"type": "string"}},
            },
        },
    },
]


def _open_app(name: str, **_: Any) -> str:
    return f'Open the "{name}" app on the phone and wait for it to load.'


def _send_message(contact: str, body: str, app: str = "Messages", **_: Any) -> str:
    return (
        f'Open {app}, find contact "{contact}", compose a new message with body: '
        f'"{body}". Send it and confirm it was sent.'
    )


def _play_music(query: str, app: str = "Spotify", **_: Any) -> str:
    return (
        f'Open {app}, search for "{query}", tap the top result, and press play.'
    )


def _set_timer(minutes: int, **_: Any) -> str:
    return f"Open the Clock app, go to the Timers tab, set a {minutes}-minute timer, and start it."


def _create_note(body: str, **_: Any) -> str:
    return f'Open the Notes app, create a new note with body: "{body}". Save it.'


def _search_web(query: str, **_: Any) -> str:
    return f'Open the default browser, search for "{query}", and show results.'


RENDERERS: dict[str, Callable[..., str]] = {
    "open_app": _open_app,
    "send_message": _send_message,
    "play_music": _play_music,
    "set_timer": _set_timer,
    "create_note": _create_note,
    "search_web": _search_web,
}


def render(call: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    """Render a Cactus function_call dict into a (tool_name, goal_string, args) triple."""
    name = call.get("name") or call.get("function", {}).get("name")
    args = call.get("arguments") or call.get("args") or call.get("function", {}).get("arguments") or {}
    if isinstance(args, str):
        import json
        args = json.loads(args)
    if name not in RENDERERS:
        raise KeyError(f"unknown tool: {name!r}")
    return name, RENDERERS[name](**args), args


def fallback_goal(transcript: str) -> str:
    return (
        f'User said: "{transcript.strip()}". '
        "Interpret this voice intent and execute the appropriate action on the phone."
    )
