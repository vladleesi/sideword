"""Landing pages.

Invite secrets arrive in a POST body after the browser reads its URL fragment.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_session
from ..invite_security import require_secure_transport
from ..models import Chat, Link, LinkType
from ..templates import templates
from .client import CLIENT_HEADERS

router = APIRouter(tags=["landing"])

_settings = get_settings()


@router.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {"public_url": _settings.public_url},
    )


@router.get("/l", response_class=HTMLResponse)
async def landing(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "landing.html", {}, headers=CLIENT_HEADERS)


class InviteLookup(BaseModel):
    token: SecretStr = Field(min_length=1, max_length=128)


@router.post("/api/v1/links/status")
async def invite_status(
    payload: InviteLookup, request: Request, session: AsyncSession = Depends(get_session),
):
    require_secure_transport(request, "Invite status requires HTTPS (or local loopback).")
    result = await session.execute(
        select(Link).where(Link.token == payload.token.get_secret_value())
    )
    link = result.scalar_one_or_none()

    status = "unknown"
    details: dict = {}
    if link is not None:
        expired = False
        if link.expires_at is not None:
            exp = link.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            expired = exp <= datetime.now(timezone.utc)
        if link.is_deleted or link.revoked_at is not None:
            status = "revoked"
        elif expired:
            status = "expired"
        elif link.chat_id is not None and (
            chat := await session.get(Chat, link.chat_id)
        ) is not None and chat.closed_at is not None:
            status = "closed"
        elif link.max_uses and link.uses_count >= link.max_uses:
            status = "used"
        elif not link.is_active:
            status = "used"
        else:
            status = "active"
        details = {"personal": link.link_type is LinkType.personal,
                   "password_required": link.password_hash is not None}

    return JSONResponse({"status": status, **details}, headers=CLIENT_HEADERS)
