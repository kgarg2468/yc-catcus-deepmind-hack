import pytest

from bridge import tools


def test_all_tools_have_required_keys():
    for t in tools.TOOLS:
        fn = t["function"]
        assert "name" in fn and "parameters" in fn
        assert fn["name"] in tools.RENDERERS


def test_render_open_app():
    name, goal, args = tools.render({"name": "open_app", "arguments": {"name": "Spotify"}})
    assert name == "open_app"
    assert "Spotify" in goal


def test_render_send_message_with_app():
    _, goal, _ = tools.render(
        {"name": "send_message", "arguments": {"contact": "Mom", "body": "home in 20", "app": "WhatsApp"}}
    )
    assert "WhatsApp" in goal
    assert "Mom" in goal
    assert "home in 20" in goal


def test_render_send_message_default_app():
    _, goal, _ = tools.render(
        {"name": "send_message", "arguments": {"contact": "Alex", "body": "hi"}}
    )
    assert "Messages" in goal


def test_render_set_timer():
    _, goal, args = tools.render({"name": "set_timer", "arguments": {"minutes": 5}})
    assert "5" in goal
    assert args["minutes"] == 5


def test_render_play_music():
    _, goal, _ = tools.render({"name": "play_music", "arguments": {"query": "Frank Ocean"}})
    assert "Spotify" in goal
    assert "Frank Ocean" in goal


def test_render_string_arguments():
    import json
    _, goal, _ = tools.render(
        {"name": "open_app", "arguments": json.dumps({"name": "Maps"})}
    )
    assert "Maps" in goal


def test_render_unknown_tool_raises():
    with pytest.raises(KeyError):
        tools.render({"name": "nuke_phone", "arguments": {}})


def test_fallback_preserves_transcript():
    goal = tools.fallback_goal("   uh, open Spotify please  ")
    assert "open Spotify please" in goal
