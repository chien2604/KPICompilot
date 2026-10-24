"""One-process WebSocket delivery. Never cache department membership."""

import asyncio
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from fastapi import HTTPException, WebSocket
from starlette.concurrency import run_in_threadpool

from core.security import decode_access_token
from db.database import SessionLocal
from services.internal_chat_service import InternalChatService


def chat_operation(method, *args):
    with SessionLocal() as db:
        return getattr(InternalChatService(db), method)(*args)


def valid_identity(token, user_id):
    payload = decode_access_token(token)
    return bool(payload and str(payload.get("sub")) == str(user_id))


@dataclass(eq=False)
class ChatConnection:
    websocket: WebSocket
    user_id: int
    token: str = field(repr=False)
    subscriptions: set = field(default_factory=set)
    typing: dict = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class ConnectionManager:
    def __init__(self):
        self.connections = set()
        self.rates = defaultdict(deque)
        self.delivery_locks = defaultdict(asyncio.Lock)

    def add(self, connection):
        if len(self.connections) >= 200 or sum(c.user_id == connection.user_id for c in self.connections) >= 5:
            return False
        self.connections.add(connection)
        return True

    def rate_allowed(self, user_id, category, maximum, seconds=10):
        window = self.rates[user_id, category]
        now = time.monotonic()
        while window and window[0] < now - seconds:
            window.popleft()
        if len(window) >= maximum:
            return False
        window.append(now)
        return True

    async def send(self, connection, event):
        try:
            async with connection.lock:
                await asyncio.wait_for(connection.websocket.send_json(event), 2)
            return True
        except (RuntimeError, OSError, asyncio.TimeoutError):
            await self.close(connection)
            return False

    async def close(self, connection):
        self.connections.discard(connection)
        try:
            await connection.websocket.close(code=1008)
        except (RuntimeError, OSError):
            pass

    async def check(self, connection, room_id=None):
        try:
            if not valid_identity(connection.token, connection.user_id):
                raise HTTPException(401)
            await run_in_threadpool(chat_operation, "actor", connection.user_id)
            if room_id is not None:
                await run_in_threadpool(chat_operation, "access", connection.user_id, room_id)
            return True
        except HTTPException as error:
            if room_id is not None:
                connection.subscriptions.discard(room_id)
                connection.typing.pop(room_id, None)
            await self.send(connection, {"type": "access.revoked", "conversation_id": room_id})
            if error.status_code in (401, 403):
                await self.close(connection)
            return False

    async def revalidate(self):
        # Called after account/department changes and periodically on open sockets.
        for connection in tuple(self.connections):
            if not await self.check(connection):
                continue
            for room_id in tuple(connection.subscriptions):
                await self.check(connection, room_id)

    async def broadcast(self, room_id, event, *, typing_user=None):
        try:
            # Restrict fan-out before checking fresh permissions for each recipient.
            with_room = await run_in_threadpool(self.participants, room_id)
        except HTTPException:
            return
        for connection in tuple(self.connections):
            if connection.user_id not in with_room:
                continue
            if typing_user is not None and (
                connection.user_id == typing_user or room_id not in connection.subscriptions
            ):
                continue
            # A guessed room ID never creates a subscription. Message notifications
            # also reach authorized peers who haven't opened this conversation yet.
            try:
                if not valid_identity(connection.token, connection.user_id):
                    await self.check(connection)
                    continue
                await run_in_threadpool(chat_operation, "access", connection.user_id, room_id)
            except HTTPException:
                if room_id in connection.subscriptions:
                    await self.check(connection, room_id)
                continue
            await self.send(connection, event)

    @staticmethod
    def participants(room_id):
        from db.models.internal_chat import InternalConversation
        with SessionLocal() as db:
            room = db.get(InternalConversation, room_id)
            return {room.user_low_id, room.user_high_id} if room else set()

    async def stop_typing(self, connection, room_id):
        connection.typing.pop(room_id, None)
        now = time.monotonic()
        if any(c.user_id == connection.user_id and c.typing.get(room_id, 0) > now for c in self.connections):
            return
        await self.broadcast(room_id, {"type": "typing", "conversation_id": room_id,
                                     "user_id": connection.user_id, "is_typing": False,
                                     "expires_in_ms": 0}, typing_user=connection.user_id)

    async def remove(self, connection):
        self.connections.discard(connection)
        for room_id in tuple(connection.typing):
            await self.stop_typing(connection, room_id)
        if not any(c.user_id == connection.user_id for c in self.connections):
            for key in list(self.rates):
                if key[0] == connection.user_id:
                    self.rates.pop(key, None)


manager = ConnectionManager()
