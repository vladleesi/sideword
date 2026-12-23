"""Tracks active WebSocket connections per user."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import timezone
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import select

from .config import get_settings
from .db import SessionLocal
from .models import Chat, ChatMember, User
from .services import open_chat_ids

HEARTBEAT_TIMEOUT_SECONDS = 75
# A credential checked this recently in the same presence pass is not checked again.
PRESENCE_RECHECK_SECONDS = 2
# Bounds parallel database checks while pushing one event to many recipients.
PUSH_CONCURRENCY = 8


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = defaultdict(set)
        self._validators: dict[WebSocket, Callable[[], Awaitable[bool]]] = {}
        self._lock = asyncio.Lock()
        self._activity: dict[WebSocket, float] = {}
        self._public_ids: dict[WebSocket, str] = {}
        self._presence: set[WebSocket] = set()
        self._presence_lock = asyncio.Lock()
        self._presence_requested = 0
        self._presence_completed = 0
        self._sending: set[WebSocket] = set()

    async def connect(
        self, user_id: int, websocket: WebSocket, validate: Callable[[], Awaitable[bool]],
        *, public_id: str,
    ) -> None:
        async with self._lock:
            if len(self._connections[user_id]) >= get_settings().max_ws_per_user:
                await websocket.close(code=1008)
                raise WebSocketDisconnect(code=1008)
            self._connections[user_id].add(websocket)
            self._validators[websocket] = validate
            self._public_ids[websocket] = public_id
            self.touch(websocket)

    async def disconnect(
        self, user_id: int, websocket: WebSocket, *, notify: bool = True
    ) -> None:
        async with self._lock:
            registered = websocket in self._validators
            self._validators.pop(websocket, None)
            self._activity.pop(websocket, None)
            self._public_ids.pop(websocket, None)
            self._presence.discard(websocket)
            sockets = self._connections.get(user_id)
            if sockets is None:
                return
            sockets.discard(websocket)
            if not sockets:
                self._connections.pop(user_id, None)
        if registered and notify:
            await self.refresh_presence()

    def touch(self, websocket: WebSocket) -> None:
        self._activity[websocket] = time.monotonic()

    def remaining(self, websocket: WebSocket) -> float:
        if websocket not in self._activity:
            return 0
        # Only clients opting into presence acquire the application heartbeat.
        if websocket not in self._presence:
            return float("inf")
        return max(0, HEARTBEAT_TIMEOUT_SECONDS - (
            time.monotonic() - self._activity[websocket]
        ))

    def is_online(self, user_id: int) -> bool:
        return bool(self._connections.get(user_id))

    async def validate(
        self, user_id: int, websocket: WebSocket, *, notify: bool = True
    ) -> bool:
        """Check this socket's credential, not another session for the same user."""
        validate = self._validators.get(websocket)
        if validate is None:
            return False
        if await validate():
            return True
        try:
            await websocket.send_json({"type": "auth_error", "reason": "invalid session"})
            await websocket.close(code=1008)
        finally:
            await self.disconnect(user_id, websocket, notify=notify)
        return False

    async def enable_presence(self, websocket: WebSocket) -> None:
        if get_settings().presence_enabled and websocket in self._validators:
            self._presence.add(websocket)
        await self.refresh_presence()

    async def refresh_presence(self, websocket: WebSocket | None = None) -> None:
        """Send short-lived, complete snapshots scoped to current DB memberships."""
        if not self._presence:
            return
        send_removed_socket = False
        full_pass = websocket is None
        if full_pass:
            self._presence_requested += 1
        request = self._presence_requested
        async with self._presence_lock:
            if full_pass:
                # A complete pass that started after this request already covers it.
                if self._presence_completed >= request:
                    return
                request = self._presence_requested
            checked_at: dict[WebSocket, float] = {}
            # Recheck each credential independently, including peers whose session
            # may have been invalidated without a local revoke notification.
            for user_id, sockets in list(self._connections.items()):
                for ws in list(sockets):
                    try:
                        if not self.remaining(ws):
                            await asyncio.wait_for(ws.close(code=1001), timeout=5)
                            await self.disconnect(user_id, ws, notify=False)
                            websocket = None
                        elif websocket is None and await asyncio.wait_for(
                            self.validate(user_id, ws, notify=False), timeout=5
                        ):
                            checked_at[ws] = time.monotonic()
                    except Exception:
                        await self.disconnect(user_id, ws, notify=False)
            observers = {
                user_id: [
                    ws for ws in sockets if ws in self._presence
                    and (websocket is None or websocket is ws)
                ]
                for user_id, sockets in self._connections.items()
            }
            observers = {uid: sockets for uid, sockets in observers.items() if sockets}
            if not observers:
                if full_pass:
                    self._presence_completed = request
                return
            async with SessionLocal() as session:
                memberships = (await session.execute(
                    select(ChatMember.user_id, ChatMember.chat_id)
                    .where(ChatMember.user_id.in_(observers),
                           ChatMember.chat_id.in_(open_chat_ids()))
                )).all()
                chat_ids = {chat_id for _, chat_id in memberships}
                peers = (await session.execute(
                    select(ChatMember.chat_id, User.id, User.public_id)
                    .join(User, User.id == ChatMember.user_id)
                    .where(ChatMember.chat_id.in_(chat_ids))
                )).all()
            chats_by_user: dict[int, set[int]] = defaultdict(set)
            for uid, cid in memberships:
                chats_by_user[uid].add(cid)
            peers_by_chat: dict[int, list[tuple[int, str]]] = defaultdict(list)
            for cid, uid, public_id in peers:
                peers_by_chat[cid].append((uid, public_id))
            for user_id, sockets in observers.items():
                snapshots = []
                lifetime = 35.0
                for chat_id in sorted(chats_by_user[user_id]):
                    online = []
                    for uid, public_id in peers_by_chat[chat_id]:
                        remaining = max(
                            (self.remaining(ws) for ws in self._connections.get(uid, ())
                             if self._public_ids.get(ws) == public_id),
                            default=0,
                        )
                        if remaining > 0:
                            online.append(public_id)
                            lifetime = min(lifetime, remaining)
                    snapshots.append({
                        "chat_id": chat_id,
                        "online": sorted(online),
                        "participants": sorted(pid for _, pid in peers_by_chat[chat_id]),
                    })
                deadline = time.monotonic() + lifetime
                for ws in sockets:
                    try:
                        recent = time.monotonic() - checked_at.get(ws, float("-inf"))
                        if (recent < PRESENCE_RECHECK_SECONDS and ws in self._validators
                                or await asyncio.wait_for(
                                    self.validate(user_id, ws, notify=False), timeout=5)):
                            payload = {
                                "type": "presence", "chats": snapshots,
                                "valid_for_ms": max(0, int((deadline - time.monotonic()) * 1000)),
                            }
                            await asyncio.wait_for(ws.send_json(payload), timeout=5)
                        else:
                            send_removed_socket = True
                    except Exception:
                        await self.disconnect(user_id, ws, notify=False)
                        send_removed_socket = True
            if full_pass:
                self._presence_completed = request
        if send_removed_socket:
            await self.refresh_presence()

    async def send_many(self, events: list[tuple[int, dict[str, Any]]]) -> None:
        """Push to recipients in parallel; one recipient's events stay in order."""
        by_user: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for user_id, payload in events:
            by_user[user_id].append(payload)
        slots = asyncio.Semaphore(PUSH_CONCURRENCY)

        async def push(user_id: int, payloads: list[dict[str, Any]]) -> None:
            async with slots:
                for payload in payloads:
                    await self.send_json(user_id, payload)

        results = await asyncio.gather(
            *(push(user_id, payloads) for user_id, payloads in by_user.items()),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result

    async def send_json(self, user_id: int, payload: dict[str, Any]) -> None:
        event = payload.get("message") or payload.get("read") or payload.get("delivery") or payload
        chat_id = event.get("chat_id") if isinstance(event, dict) else None
        if chat_id is not None:
            async with SessionLocal() as session:
                query = select(ChatMember.id).where(
                    ChatMember.user_id == user_id, ChatMember.chat_id == chat_id,
                )
                if payload.get("type") != "chat_state":
                    query = query.where(ChatMember.chat_id.in_(open_chat_ids()))
                if await session.scalar(query) is None:
                    return
        sockets = list(self._connections.get(user_id, ()))
        for ws in sockets:
            if ws in self._sending:
                continue  # Pending rows remain available to polling; never queue live pushes.
            self._sending.add(ws)
            try:
                if await self.validate(user_id, ws):
                    await asyncio.wait_for(ws.send_json(payload), timeout=5)
            except Exception:
                await self.disconnect(user_id, ws)
            finally:
                self._sending.discard(ws)

    async def notify_chat_state(self, chat_id: int) -> None:
        async with SessionLocal() as session:
            chat = await session.get(Chat, chat_id)
            if chat is None:
                return
            closed_at = (chat.closed_at.replace(tzinfo=timezone.utc).isoformat()
                         if chat.closed_at is not None else None)
            users = list((await session.scalars(select(ChatMember.user_id).where(
                ChatMember.chat_id == chat_id,
            ))).all())
        for user_id in users:
            await self.send_json(user_id, {
                "type": "chat_state", "chat_id": chat_id, "closed_at": closed_at,
            })
        await self.refresh_presence()

    async def revoke(self, user_ids: set[int]) -> None:
        """Recheck affected users; close only sockets whose credentials are invalid."""

        for user_id in user_ids:
            sockets = list(self._connections.get(user_id, ()))
            for ws in sockets:
                try:
                    await self.validate(user_id, ws)
                except Exception:
                    await self.disconnect(user_id, ws)


manager = ConnectionManager()
