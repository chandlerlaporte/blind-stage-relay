"""Request dependencies: state access and token authentication."""

from __future__ import annotations

import secrets

from fastapi import Depends, Header, HTTPException, Request

from .state import AppState

TOKEN_HEADER = "X-ChessVision-Token"
ADMIN_HEADER = "X-ChessVision-Admin"


def get_state(request: Request) -> AppState:
    return request.app.state.cv


def require_token(request: Request, x_chessvision_token: str | None = Header(default=None)) -> None:
    st: AppState = request.app.state.cv
    if not x_chessvision_token or not secrets.compare_digest(x_chessvision_token, st.config.api_token):
        raise HTTPException(status_code=401, detail={"error": "unauthorized", "message": "Missing or invalid API token."})


def require_admin(request: Request, x_chessvision_admin: str | None = Header(default=None)) -> None:
    st: AppState = request.app.state.cv
    if not x_chessvision_admin or not secrets.compare_digest(x_chessvision_admin, st.config.admin_token):
        raise HTTPException(status_code=401, detail={"error": "unauthorized", "message": "Admin token required."})


State = Depends(get_state)
