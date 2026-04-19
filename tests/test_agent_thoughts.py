import logging

from bridge import agent_thoughts


def test_bridge_forwards_minitap_logs(capsys):
    agent_thoughts.install()
    agent_thoughts.set_intent("intent-xyz")
    try:
        logging.getLogger("minitap.mobile_use.agents.planner").info("Starting Planner Agent...")
    finally:
        agent_thoughts.clear_intent()
    out = capsys.readouterr().out
    assert "agent.thought" in out
    assert "intent-xyz" in out
    assert "Starting Planner Agent" in out


def test_bridge_is_idempotent():
    agent_thoughts.install()
    agent_thoughts.install()
    target = logging.getLogger("minitap")
    bridges = [h for h in target.handlers if h.__class__.__name__ == "_MobileUseLogBridge"]
    assert len(bridges) == 1


def test_no_intent_id_when_unset(capsys):
    agent_thoughts.install()
    agent_thoughts.clear_intent()
    logging.getLogger("minitap.other").info("plain message")
    out = capsys.readouterr().out
    assert "plain message" in out
    assert "intent_id=None" in out or '"intent_id": null' in out or '"intent_id":null' in out
