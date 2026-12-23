"""Bounded per-peer capacity, rate windows, key separation and response headers."""

import asyncio
import hashlib
import hmac
import time

import jwt
import pytest
from csrf_client import TestClient

from app import guards, message_keys
from app.config import get_settings
from app.guards import SecurityGuards, peer_key
from app.link_preview import _decode_html
from app.main import create_app
from app.routers import admin_auth, link_previews
from app.security import create_admin_token, create_client_token, decode_admin_token, purpose_key


def http_scope(peer="192.0.2.1", *, method="POST", path="/api/v1/ack/exact", headers=()):
    return {"type": "http", "method": method, "path": path, "scheme": "http",
            "client": (peer, 1), "server": ("testserver", 80), "headers": list(headers)}


async def status_of(guard, scope, receive=None):
    sent = []

    async def empty():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    await guard(scope, receive or empty, send)
    return sent[0]["status"] if sent else None


@pytest.mark.parametrize("header,meta,expected", [
    ("windows-1251", None, "Привет"),
    (None, "windows-1251", "Привет"),
    ("shift_jis", None, "日本"),
    ("iso-8859-1", None, "café"),
])
def test_preview_decodes_declared_web_encodings(header, meta, expected):
    page = f'<meta charset="{meta or header}"><title>{expected}</title>'
    assert expected in _decode_html(page.encode(meta or header), header)


@pytest.mark.parametrize("charset", ["punycode", "idna", "utf-7", "unicode_escape", "hz"])
@pytest.mark.parametrize("declared_in", ["header", "meta"])
def test_preview_never_decodes_with_encodings_outside_the_web_platform(charset, declared_in):
    body = f'<meta charset="{charset}"><title>+ADw-b+AD4- \\u003c</title>'.encode() + b"a" * 65536
    started = time.monotonic()
    text = _decode_html(body, charset if declared_in == "header" else None)
    assert text == body.decode("utf-8")
    assert time.monotonic() - started < 1


def test_ipv6_networks_share_one_peer_and_ipv4_hosts_stay_separate():
    assert peer_key("2001:db8:1:2::1") == peer_key("2001:db8:1:2:ffff::9")
    assert peer_key("2001:db8:1:2::1") != peer_key("2001:db8:1:3::1")
    assert peer_key("::ffff:192.0.2.1") == peer_key("192.0.2.1") == "192.0.2.1"
    assert peer_key("192.0.2.1") != peer_key("192.0.2.2")
    assert peer_key("unknown") == "unknown"


def test_request_rate_counts_an_ipv6_network_and_resets_after_its_window(monkeypatch):
    monkeypatch.setattr(get_settings(), "requests_per_minute", 2)
    clock = [1000.0]
    monkeypatch.setattr(guards.time, "monotonic", lambda: clock[0])

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 204, "headers": []})

    async def scenario():
        guard = SecurityGuards(app)
        assert await status_of(guard, http_scope("2001:db8::1")) == 204
        clock[0] += 30
        assert await status_of(guard, http_scope("192.0.2.9")) == 204
        assert await status_of(guard, http_scope("2001:db8::2")) == 204
        assert await status_of(guard, http_scope("2001:db8::3")) == 429
        clock[0] += 29.9
        assert await status_of(guard, http_scope("2001:db8::1")) == 429
        clock[0] += 0.1  # Exactly 60 seconds after the first request.
        assert await status_of(guard, http_scope("2001:db8::1")) == 204
        assert list(guard.rates) == ["192.0.2.9", "2001:db8::/64"]
        clock[0] += 60
        assert await status_of(guard, http_scope("198.51.100.1")) == 204
        assert list(guard.rates) == ["198.51.100.1"]
    asyncio.run(scenario())


def test_full_rate_table_rejects_new_peers_only_while_entries_are_live(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(guards.time, "monotonic", lambda: clock[0])

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 204, "headers": []})

    async def scenario():
        guard = SecurityGuards(app)
        for index in range(10000):
            guard.rates[f"peer-{index}"] = (1060.0 + (index > 0), 1)
        assert await status_of(guard, http_scope()) == 429
        assert await status_of(guard, http_scope("peer-5")) == 204
        clock[0] = 1060.0
        assert await status_of(guard, http_scope()) == 204
        assert len(guard.rates) == 10000
    asyncio.run(scenario())


def test_preview_limit_slides_per_user_and_forgets_idle_users(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(link_previews.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(link_previews, "MAX_TRACKED_USERS", 2)
    limiter = link_previews._Limiter()
    assert limiter.allow(1, 2)
    clock[0] += 10
    assert limiter.allow(2, 2)
    clock[0] += 10
    assert limiter.allow(1, 2)
    assert not limiter.allow(1, 2)
    assert not limiter.allow(3, 2)  # The tracking table is full.
    clock[0] = 1060.0
    assert limiter.allow(1, 2)  # Only the first request has left the window.
    assert not limiter.allow(1, 2)
    clock[0] = 1070.0
    assert limiter.allow(3, 2)  # User 2 expired although user 1 was seen first.
    assert set(limiter.requests) == {1, 3}


@pytest.mark.parametrize("header", [(b"content-length", b"10"), (b"transfer-encoding", b"chunked")])
def test_slow_uploads_from_one_peer_leave_room_for_others(header):
    async def scenario():
        release = asyncio.Event()

        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 204, "headers": []})

        async def slow():
            await release.wait()
            return {"type": "http.request", "body": b"0123456789", "more_body": False}

        guard = SecurityGuards(app)
        limit = get_settings().max_uploads_per_peer
        assert limit < get_settings().max_http_concurrency
        slow_scope = http_scope(headers=[header])
        tasks = [asyncio.create_task(status_of(guard, slow_scope, slow)) for _ in range(limit)]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert guard.http_requests == limit
        assert await status_of(guard, slow_scope, slow) == 429
        # The same peer can still make requests without a body, and others can upload.
        assert await status_of(guard, http_scope(method="GET", path="/api/v1/poll")) == 204
        assert await status_of(guard, http_scope("192.0.2.2", headers=[header])) == 204
        release.set()
        assert await asyncio.gather(*tasks) == [204] * limit
        assert guard.http_requests == 0
        assert not guard.peer_uploads
    asyncio.run(scenario())


def test_running_handlers_do_not_count_as_uploads():
    async def scenario():
        finish = asyncio.Event()

        async def app(scope, receive, send):
            await finish.wait()
            await send({"type": "http.response.start", "status": 204, "headers": []})

        guard = SecurityGuards(app)
        scope = http_scope(headers=[(b"content-length", b"0")])
        body_scope = http_scope(headers=[(b"content-length", b"1")])

        async def one_byte():
            return {"type": "http.request", "body": b"x", "more_body": False}

        total = get_settings().max_http_concurrency
        tasks = [asyncio.create_task(status_of(guard, body_scope, one_byte)) for _ in range(total)]
        while guard.http_requests < total or guard.peer_uploads:
            await asyncio.sleep(0)
        assert await status_of(guard, scope) == 429  # The shared limit still applies.
        finish.set()
        assert await asyncio.gather(*tasks) == [204] * total
    asyncio.run(asyncio.wait_for(scenario(), 10))


def test_one_peer_cannot_take_every_websocket(monkeypatch):
    monkeypatch.setattr(get_settings(), "max_ws_per_peer", 2)

    async def scenario():
        finish = asyncio.Event()

        async def app(scope, receive, send):
            await finish.wait()

        async def receive():
            return {"type": "websocket.connect"}

        async def attempt(peer):
            sent = []

            async def send(message):
                sent.append(message)
            await guard({"type": "websocket", "path": "/ws", "scheme": "ws", "headers": [],
                         "client": (peer, 1)}, receive, send)
            return sent

        guard = SecurityGuards(app)
        held = [asyncio.create_task(attempt("192.0.2.1")) for _ in range(2)]
        await asyncio.sleep(0)
        assert await attempt("192.0.2.1") == [{"type": "websocket.close", "code": 1008}]
        other = asyncio.create_task(attempt("192.0.2.2"))
        await asyncio.sleep(0)
        assert guard.connections == 3
        finish.set()
        assert await asyncio.gather(*held, other) == [[], [], []]
        assert guard.connections == 0
        assert not guard.peer_connections
    asyncio.run(scenario())


def test_each_use_of_the_signing_secret_has_its_own_key():
    secret = get_settings().secret_key
    keys = [purpose_key(name) for name in ("client-token", "admin-token", "admin-csrf",
                                           "login-limit")]
    assert len({*keys, secret.encode()}) == 5
    assert all(len(key) == 32 for key in keys)
    # A client token relabelled as an administrator token no longer has a valid signature.
    claims = jwt.decode(create_client_token(1, "pid", 1, "sid"), purpose_key("client-token"),
                        algorithms=["HS256"])
    forged = jwt.encode({**claims, "typ": "admin"}, purpose_key("client-token"), algorithm="HS256")
    with pytest.raises(jwt.InvalidSignatureError):
        decode_admin_token(forged)
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(create_admin_token(1, "admin", "sid"), secret, algorithms=["HS256"])
    unscoped = hmac.new(secret.encode(), b"nonce|", hashlib.sha256).hexdigest()
    assert guards.csrf_token("", "nonce") != f"nonce.{unscoped}"


def test_unknown_admin_names_cost_the_same_password_check(monkeypatch):
    checked = []
    original = admin_auth.verify_password

    def record(password, password_hash):
        checked.append(password_hash)
        return original(password, password_hash)

    monkeypatch.setattr(admin_auth, "verify_password", record)
    with TestClient(create_app()) as client:
        unknown = client.post("/admin/login", data={"username": "nobody", "password": "wrong"})
        known = client.post("/admin/login", data={"username": "admin", "password": "wrong"})
    assert unknown.status_code == known.status_code == 401
    assert len(checked) == 2
    assert checked[0].split("$")[:3] == checked[1].split("$")[:3]  # Same algorithm and cost.


def test_unknown_admin_name_is_refused_even_if_the_placeholder_matches(monkeypatch):
    monkeypatch.setattr(admin_auth, "verify_password", lambda *_: True)
    with TestClient(create_app()) as client:
        response = client.post("/admin/login", data={"username": "nobody", "password": "x"})
    assert response.status_code == 401


def test_repeated_public_key_checks_parse_the_point_once(monkeypatch):
    from message_key_fixtures import public_key

    key, invalid = public_key(), b"\x04" + b"\xff" * 64
    message_keys._point_on_curve.cache_clear()
    assert [message_keys.valid_public_key(key) for _ in range(3)] == [True] * 3
    assert [message_keys.valid_public_key(invalid) for _ in range(3)] == [False] * 3
    assert not message_keys.valid_public_key(key[:-1])
    info = message_keys._point_on_curve.cache_info()
    assert (info.misses, info.hits) == (2, 4)
    assert info.maxsize is not None


def test_private_responses_are_not_sniffed_framed_or_scripted():
    with TestClient(create_app()) as client:
        responses = {path: client.get(path) for path in (
            "/admin/login", "/api/v1/me", "/client", "/health", "/missing")}
        static = client.get("/static/mark.svg")
    for response in responses.values():
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
    admin_policy = responses["/admin/login"].headers["content-security-policy"]
    assert "default-src 'none'" in admin_policy
    assert "script-src 'self'" in admin_policy
    assert "unsafe" not in admin_policy
    # The messenger keeps its own stricter policy.
    client_policy = responses["/client"].headers["content-security-policy"]
    assert "require-trusted-types-for 'script'" in client_policy
    assert "x-frame-options" not in static.headers
