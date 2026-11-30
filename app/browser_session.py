"""Bind browser session and admission handles to an HttpOnly device cookie."""

import base64
import hmac
import re
import secrets

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import SecretStr

from .guards import local_transport
from .invite_security import require_secure_transport

COOKIE = "__Host-sideword-device"
HANDLE = re.compile(r"[A-Za-z0-9_-]{43}")


def check_browser_request(request: Request) -> None:
    require_secure_transport(request, "Browser sessions require HTTPS (or local loopback).")
    origin = request.headers.get("origin")
    same_origin = origin == f"{request.url.scheme}://{request.url.netloc}"
    if origin in {None, "null"}:
        # Older WebKit can omit Fetch Metadata. A custom header still requires a
        # CORS preflight from any other origin; this service grants no CORS access.
        same_origin = request.headers.get("sec-fetch-site") in {None, "same-origin"}
    if not same_origin or request.headers.get("x-sideword-client") != "web":
        raise HTTPException(403, "invalid browser request origin")


def cookie_name(request: Request) -> str:
    # WebKit can reject Secure cookies on plain localhost (bug 232088). The
    # exception is limited to HTTP with both a literal loopback peer and local Host.
    if request.url.scheme == "http" and local_transport(request.scope):
        return f"sideword-local-device-{request.url.port or 80}"
    return COOKIE


def device_cookie(request: Request) -> str:
    check_browser_request(request)
    cookie = request.cookies.get(cookie_name(request), "")
    if not HANDLE.fullmatch(cookie):
        raise HTTPException(401, "browser device cookie unavailable")
    return cookie


def setup_browser_device(request: Request) -> Response:
    check_browser_request(request)
    response = JSONResponse({"ready": True}, headers={"Cache-Control": "no-store"})
    cookie = request.cookies.get(cookie_name(request), "")
    if not HANDLE.fullmatch(cookie):
        cookie = secrets.token_urlsafe(32)
    name = cookie_name(request)
    response.set_cookie(name, cookie, secure=name == COOKIE, httponly=True, samesite="strict",
                        path="/", max_age=34560000)
    return response


def bound_credential(cookie: str, purpose: str, handle: SecretStr) -> SecretStr:
    value = handle.get_secret_value()
    if not HANDLE.fullmatch(value):
        raise HTTPException(422, "invalid browser credential handle")
    digest = hmac.digest(cookie.encode("ascii"), (purpose + ":" + value).encode("ascii"), "sha256")
    return SecretStr(base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii"))
