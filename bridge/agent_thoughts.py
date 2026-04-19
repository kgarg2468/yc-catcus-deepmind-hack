import logging
from contextvars import ContextVar

import structlog

_intent_id: ContextVar[str | None] = ContextVar("wooly_intent_id", default=None)
_log = structlog.get_logger()


def set_intent(intent_id: str) -> None:
    _intent_id.set(intent_id)


def clear_intent() -> None:
    _intent_id.set(None)


class _MobileUseLogBridge(logging.Handler):
    """Forward minitap.mobile_use stdlib log records into structlog, tagged with intent_id."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
        except Exception:
            return
        if not msg.strip():
            return
        level_name = record.levelname.lower()
        log_method = getattr(_log, level_name, _log.info)
        log_method(
            "agent.thought",
            intent_id=_intent_id.get(),
            logger=record.name,
            msg=msg,
        )


def install() -> None:
    """Attach the bridge to the minitap logger namespace. Idempotent."""
    target = logging.getLogger("minitap")
    if any(isinstance(h, _MobileUseLogBridge) for h in target.handlers):
        return
    handler = _MobileUseLogBridge()
    handler.setLevel(logging.INFO)
    target.addHandler(handler)
    target.setLevel(logging.INFO)
    target.propagate = False
