"""Fewer queries, writes and waits must not change relay results."""

import asyncio
import base64
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, select, text
from test_exact_delivery import headers, poll, read, reference, room, send  # noqa: F401
from test_presence import connect, isolated_connection_registry, snapshot  # noqa: F401
from test_presence import room as presence_room
from test_ws_auth import _create_websocket_user, _websocket_token

from app.config import get_settings
from app.db import SessionLocal, engine
from app.deps import resolve_client_user, touch_last_seen
from app.main import create_app
from app.models import Chat, ClientSession, Link, PendingMessage, User
from app.routers.chats import ws_manager
from app.services import get_user_chats, load_chat_info, load_chat_infos
from app.ws_manager import ConnectionManager


class Statements:
    def __enter__(self):
        self.seen = []
        event.listen(engine.sync_engine, "before_cursor_execute", self.record)
        return self

    def record(self, connection, cursor, statement, parameters, context, executemany):
        self.seen.append(statement)

    def __exit__(self, *_):
        event.remove(engine.sync_engine, "before_cursor_execute", self.record)

    def count(self, prefix):
        return sum(item.lstrip().upper().startswith(prefix) for item in self.seen)


def body(users, message_id, ciphertext="eA==", sender=0):
    return {"client_message_id": message_id, "envelopes": [
        {"recipient_public_id": user["user"]["public_id"], "ciphertext": ciphertext}
        for index, user in enumerate(users) if index != sender]}


@pytest.mark.parametrize("authenticated", [False, True])
def test_binary_websocket_frame_closes_cleanly_and_releases_the_socket(authenticated):
    from csrf_client import TestClient
    from starlette.websockets import WebSocketDisconnect

    from app.routers import ws as ws_route

    user, link = asyncio.run(_create_websocket_user())
    token = _websocket_token(user, link)
    with TestClient(create_app()) as client:
        with client.websocket_connect("/ws") as websocket:
            if authenticated:
                websocket.send_json({"type": "auth", "token": token})
                assert websocket.receive_json()["type"] == "hello"
            websocket.send_bytes(b"\x00binary")
            with pytest.raises(WebSocketDisconnect) as closed:
                websocket.receive_json()
            assert closed.value.code == 1008
        assert not ws_route.manager.is_online(user.id)


def test_last_seen_changes_once_per_minute():
    start = datetime(2026, 12, 1, 10, 0, 5, tzinfo=timezone.utc)
    user = User(last_seen_at=None)
    touch_last_seen(user, start)
    assert user.last_seen_at == start
    touch_last_seen(user, start + timedelta(seconds=54))
    assert user.last_seen_at == start
    touch_last_seen(user, start + timedelta(seconds=55))
    assert user.last_seen_at == start + timedelta(seconds=55)
    user.last_seen_at = start.replace(tzinfo=None)  # SQLite returns naive UTC values.
    touch_last_seen(user, start + timedelta(seconds=1))
    assert user.last_seen_at == start.replace(tzinfo=None)


def test_polling_within_one_minute_performs_no_write(room, monkeypatch):  # noqa: F811
    client, users = room()
    moment = datetime.now(timezone.utc) + timedelta(minutes=5)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment

    # Tokens are checked by PyJWT's own clock; only the activity clock is fixed.
    monkeypatch.setattr("app.deps.datetime", Clock)
    poll(client, users[0])
    with Statements() as statements:
        poll(client, users[0])
        poll(client, users[0])
    assert statements.count("UPDATE") == 0
    moment += timedelta(minutes=1)
    with Statements() as statements:
        poll(client, users[0])
    assert statements.count("UPDATE") == 1


@pytest.mark.parametrize("change", [
    "none", "revoked_session", "revoked_link", "deleted_link", "expired_link", "expired_session",
    "inactive_user", "changed_identity", "consumed_link",
])
def test_session_resolution_uses_one_query_and_keeps_every_check(change):
    async def scenario():
        user, link = await _create_websocket_user()
        return user, link
    user, link = asyncio.run(scenario())
    token = _websocket_token(user, link)
    past = datetime(2000, 1, 1, tzinfo=timezone.utc)

    async def check():
        async with SessionLocal() as session:
            stored = await session.scalar(select(ClientSession).where(
                ClientSession.user_id == user.id))
            invite = await session.get(Link, link.id)
            member = await session.get(User, user.id)
            if change == "revoked_session":
                stored.revoked = True
            elif change == "expired_session":
                stored.expires_at = past
            elif change == "revoked_link":
                invite.revoked_at = past
            elif change == "deleted_link":
                invite.is_deleted = True
            elif change == "expired_link":
                invite.expires_at = past
            elif change == "consumed_link":
                invite.is_active = False
            elif change == "inactive_user":
                member.is_active = False
            elif change == "changed_identity":
                member.public_id = f"new-{member.public_id}"
            await session.commit()
        async with SessionLocal() as session:
            with Statements() as statements:
                resolved = await resolve_client_user(session, token)
            assert statements.count("SELECT") == 1
            return resolved
    resolved = asyncio.run(check())
    if change in {"none", "consumed_link"}:
        assert resolved.id == user.id
    else:
        assert resolved is None


def test_profile_loads_all_rosters_in_one_query_with_unchanged_content(room):  # noqa: F811
    client, users = room(3)
    owner = users[0]

    async def join_more():
        async with SessionLocal() as session:
            user = await session.scalar(select(User).where(
                User.public_id == owner["user"]["public_id"]))
            peers = (await session.scalars(select(User).order_by(User.id.desc()).limit(3))).all()
            from app.models import ChatMember, ChatType
            for index in range(4):
                chat = Chat(chat_type=ChatType.group, title=f"Room {index}")
                session.add(chat)
                await session.flush()
                for person in {user, *peers[:index]}:
                    session.add(ChatMember(chat_id=chat.id, user_id=person.id,
                                           display_name=f"Name {index}"))
            await session.commit()
        async with SessionLocal() as session:
            user = await session.scalar(select(User).where(User.id == user.id))
            chats = await get_user_chats(session, user)
            single = [await load_chat_info(session, chat) for chat in chats]
        async with SessionLocal() as session:
            chats = await get_user_chats(session, user)
            with Statements() as statements:
                together = await load_chat_infos(session, chats)
            assert statements.count("SELECT") == 1
            assert await load_chat_infos(session, []) == []
        assert together == single
        return [chat.model_dump(mode="json") for chat in together]

    expected = asyncio.run(join_more())
    assert len(expected) == 5
    assert client.get("/api/v1/me", headers=headers(owner)).json()["chats"] == expected


@pytest.mark.parametrize("setting,limit", [
    ("max_pending_messages", None),
    ("max_pending_per_sender", 4),
    ("max_pending_per_chat", 4),
    ("max_pending_bytes_per_sender", 4),
    ("max_pending_bytes_per_chat", 4),
])
def test_combined_quota_query_keeps_each_boundary(room, monkeypatch, setting, limit):  # noqa: F811
    client, users = room(3)
    _, other = room()
    send(client, other)  # Another room and sender must count only toward global totals.
    if setting == "max_pending_messages":
        async def queued():
            async with SessionLocal() as session:
                return len((await session.scalars(select(PendingMessage.id))).all())
        limit = asyncio.run(queued()) + 4
    monkeypatch.setattr(f"app.routers.chats._settings.{setting}", limit)
    chat = users[0]["chat"]["id"]
    statuses = [client.post(f"/api/v1/chats/{chat}/messages", headers=headers(users[0]),
                            json=body(users, f"quota-{index}")).status_code for index in range(3)]
    assert statuses == [200, 200, 429]
    # An exact retry of an accepted send is still answered from the ledger.
    assert client.post(f"/api/v1/chats/{chat}/messages", headers=headers(users[0]),
                       json=body(users, "quota-0")).status_code == 200


def test_quota_and_retry_lookups_use_their_indexes(room):  # noqa: F811
    room()

    async def plans():
        async with SessionLocal() as session:
            totals = ("SELECT count(id), sum(length(ciphertext)), "
                      "count(id) FILTER (WHERE sender_id = 1), "
                      "count(id) FILTER (WHERE chat_id = 1) FROM pending_messages")
            plan = (await session.execute(text("EXPLAIN QUERY PLAN " + totals))).all()
            # Plan wording differs between SQLite releases, so inspect the compiled steps:
            # each is (address, opcode, cursor, root page or column, ...).
            steps = (await session.execute(text("EXPLAIN " + totals))).all()
            root = await session.scalar(text(
                "SELECT rootpage FROM sqlite_master WHERE name = 'pending_messages'"))
            table = {step[2] for step in steps if step[1] == "OpenRead" and step[3] == root}
            table_reads = [step for step in steps if step[1] == "Column" and step[2] in table]
            orphan = (await session.execute(text(
                "EXPLAIN QUERY PLAN SELECT id FROM pending_messages WHERE chat_id = 1 "
                "AND sender_id = 1 AND client_message_id = 'x' LIMIT 1"))).all()
            return str(plan), table_reads, str(orphan)
    plan, table_reads, orphan = asyncio.run(plans())
    assert "ix_pending_messages_quota" in plan
    assert table_reads == []  # Totals come from the index alone, never from stored messages.
    assert "ix_pending_messages_identity" in orphan


def test_retry_digest_is_independent_of_envelope_order(room):  # noqa: F811
    client, users = room(3)
    request = body(users, "ordered")
    request["envelopes"][1]["ciphertext"] = base64.b64encode(b"second").decode()
    url = f"/api/v1/chats/{users[0]['chat']['id']}/messages"
    first = client.post(url, headers=headers(users[0]), json=request)
    request["envelopes"].reverse()
    assert client.post(url, headers=headers(users[0]), json=request).json() == first.json()
    request["envelopes"][0]["ciphertext"] = "eQ=="
    assert client.post(url, headers=headers(users[0]), json=request).status_code == 409
    request["channel"] = "media"
    assert client.post(url, headers=headers(users[0]), json=request).status_code == 409


def test_slow_recipient_does_not_delay_others_and_events_stay_ordered(monkeypatch):
    async def scenario():
        manager = ConnectionManager()
        release, delivered = asyncio.Event(), []

        async def send_json(user_id, payload):
            if user_id == 1:
                await release.wait()
            await asyncio.sleep(0)
            delivered.append((user_id, payload["n"]))

        monkeypatch.setattr(manager, "send_json", send_json)
        events = [(1, {"n": 1}), (2, {"n": 1}), (1, {"n": 2}), (2, {"n": 2}), (3, {"n": 1})]
        task = asyncio.create_task(manager.send_many(events))
        while len(delivered) < 3:
            await asyncio.sleep(0)
        assert sorted(delivered) == [(2, 1), (2, 2), (3, 1)]
        assert delivered.index((2, 1)) < delivered.index((2, 2))
        release.set()
        await task
        assert delivered[-2:] == [(1, 1), (1, 2)]
    asyncio.run(asyncio.wait_for(scenario(), 10))


def test_push_failure_is_reported_after_other_recipients_are_served(monkeypatch):
    async def scenario():
        manager, delivered = ConnectionManager(), []

        async def send_json(user_id, payload):
            if user_id == 1:
                raise RuntimeError("lookup failed")
            await asyncio.sleep(0)
            delivered.append(user_id)

        monkeypatch.setattr(manager, "send_json", send_json)
        with pytest.raises(RuntimeError, match="lookup failed"):
            await manager.send_many([(1, {}), (2, {}), (3, {})])
        assert delivered == [2, 3]
    asyncio.run(scenario())


def test_receipts_are_not_pushed_to_a_sender_who_left_the_room(room, monkeypatch):  # noqa: F811
    client, users = room()
    send(client, users)
    message = poll(client, users[1])["messages"][0]
    pushed = []

    class Socket:
        async def send_json(self, payload):
            pushed.append(payload)

        async def close(self, code):
            pass

    async def join_and_leave(member):
        from sqlalchemy import delete

        from app.models import ChatMember
        async with SessionLocal() as session:
            sender = await session.scalar(select(User).where(
                User.public_id == users[0]["user"]["public_id"]))
            if not member:
                await session.execute(delete(ChatMember).where(ChatMember.user_id == sender.id))
                await session.commit()

        async def valid():
            return True
        await ws_manager.connect(sender.id, socket, valid, public_id=sender.public_id)
        return sender.id

    socket = Socket()
    sender_id = client.portal.call(join_and_leave, False)
    try:
        assert read(client, users[1], reference(message)).status_code == 200
        assert pushed == []
    finally:
        client.portal.call(ws_manager.disconnect, sender_id, socket)


def test_queued_presence_refreshes_share_one_pass(monkeypatch):
    cid, _, alice, bob, _, alice_link, bob_link, _ = asyncio.run(presence_room())
    from csrf_client import TestClient

    from app.routers import ws as ws_route
    current = ws_route.manager
    passes, checks = [], []
    original = current.validate

    async def count(user_id, websocket, *, notify=True):
        checks.append(user_id)
        return await original(user_id, websocket, notify=notify)

    async def burst():
        monkeypatch.setattr(current, "validate", count)
        async with current._presence_lock:  # Every request below has to queue.
            waiting = [asyncio.create_task(current.refresh_presence()) for _ in range(5)]
            await asyncio.sleep(0)
        await asyncio.gather(*waiting)
        passes.append(list(checks))
        checks.clear()
        await current.refresh_presence()
        passes.append(list(checks))

    with TestClient(create_app()) as client, connect(client, alice, alice_link) as a:
        snapshot(a, cid, [alice])
        with connect(client, bob, bob_link) as b:
            snapshot(b, cid, [alice, bob])
            snapshot(a, cid, [alice, bob])
            client.portal.call(burst)
            monkeypatch.setattr(current, "validate", original)
            for _ in range(2):  # One shared snapshot for the burst, one for the later call.
                snapshot(a, cid, [alice, bob])
                snapshot(b, cid, [alice, bob])
            a.send_text("ping")
            assert a.receive_text() == "pong"
    assert [sorted(item) for item in passes] == [sorted([alice.id, bob.id])] * 2


def test_slow_presence_pass_checks_an_old_credential_again(monkeypatch):
    cid, _, alice, _, _, alice_link, _, _ = asyncio.run(presence_room())
    from csrf_client import TestClient

    from app.routers import ws as ws_route
    current = ws_route.manager
    monkeypatch.setattr("app.ws_manager.PRESENCE_RECHECK_SECONDS", 0)
    results = iter([True, False])

    async def validate(user_id, websocket, *, notify=True):
        valid = next(results)
        if not valid:
            await websocket.send_json({"type": "auth_error", "reason": "invalid session"})
            await current.disconnect(user_id, websocket, notify=notify)
        return valid

    async def refresh():
        monkeypatch.setattr(current, "validate", validate)
        await current.refresh_presence()

    with TestClient(create_app()) as client, connect(client, alice, alice_link) as a:
        snapshot(a, cid, [alice])
        client.portal.call(refresh)
        assert a.receive_json()["type"] == "auth_error"


def test_handshake_releases_its_database_connection_before_sending(monkeypatch):
    from csrf_client import TestClient
    from starlette.websockets import WebSocket

    user, link = asyncio.run(_create_websocket_user())
    token = _websocket_token(user, link)
    held = []
    original = WebSocket.send_json

    async def send_json(self, data, mode="text"):
        if data.get("type") == "hello":
            held.append(engine.pool.checkedout())
        await original(self, data, mode)

    with TestClient(create_app()) as client:
        while engine.pool.checkedout():  # Startup cleanup may still hold a connection.
            client.portal.call(asyncio.sleep, 0.01)
        monkeypatch.setattr(WebSocket, "send_json", send_json)
        with client.websocket_connect("/ws") as websocket:
            websocket.send_json({"type": "auth", "token": token})
            assert websocket.receive_json()["type"] == "hello"
    assert held == [0]


def test_settings_keep_room_for_other_peers():
    settings = get_settings()
    assert settings.max_uploads_per_peer < settings.max_http_concurrency
    assert settings.max_ws_per_peer < settings.max_ws_connections
