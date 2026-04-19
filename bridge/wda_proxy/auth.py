"""Bearer-token auth dependency for the WDA proxy."""

import hmac
import os
from fastapi import Header, HTTPException, status


def require_bearer(authorization: str | None = Header(default=None)) -> None:
    expected = os.environ.get("PROXY_TOKEN")
    if not expected:
        raise HTTPException(
            status_code=500,
            detail="server misconfigured: PROXY_TOKEN not set",
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
        )
    provided = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid token",
        )
