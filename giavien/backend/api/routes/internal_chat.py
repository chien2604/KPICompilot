import asyncio
import json
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from core.config import get_settings
from core.deps import get_current_user
from core.security import decode_access_token
from db.database import get_db
from db.models.users import User
from realtime.connection_manager import ChatConnection, chat_operation, manager
from schemas.internal_chat import ChatAuth, ChatEvent, DirectChatIn, ReadChatIn
from services.internal_chat_service import InternalChatService

router = APIRouter(prefix="/internal-chat", tags=["internal-chat"])
ws_router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/colleagues")
def colleagues(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return InternalChatService(db).colleagues(user.id)


@router.get("/conversations")
def conversations(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return InternalChatService(db).conversations(user.id)


@router.post("/direct")
def direct(payload: DirectChatIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return InternalChatService(db).create_direct(user.id, payload.target_user_id)


@router.get("/conversations/{conversation_id}/messages")
def messages(conversation_id: int, before_id: int | None = Query(None, gt=0),
             after_id: int | None = Query(None, ge=0), limit: int = Query(30, ge=1, le=100),
             db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return InternalChatService(db).history(user.id, conversation_id, before_id, after_id, limit)


@router.post("/conversations/{conversation_id}/read")
def read(conversation_id: int, payload: ReadChatIn,
         db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return InternalChatService(db).read(user.id, conversation_id, payload.last_read_message_id)


async def handle_event(connection, event):
    user_id = connection.user_id
    if not manager.rate_allowed(user_id, "events", 100):
        raise HTTPException(429, "Bạn thao tác quá nhanh. Vui lòng thử lại sau.")
    if not await manager.check(connection):
        return
    if event.type == "heartbeat":
        await manager.send(connection, {"type": "heartbeat"})
        return
    room_id = event.conversation_id
    if room_id is None:
        raise HTTPException(400, "Thiếu mã cuộc trò chuyện.")
    actor, _, _ = await run_in_threadpool(chat_operation, "access", user_id, room_id)
    if event.type == "subscribe":
        if len(connection.subscriptions) >= 100:
            raise HTTPException(429, "Đã mở quá nhiều cuộc trò chuyện.")
        connection.subscriptions.add(room_id)
        await manager.send(connection, {"type": "subscribed", "conversation_id": room_id})
    elif event.type == "unsubscribe":
        connection.subscriptions.discard(room_id)
        await manager.stop_typing(connection, room_id)
    elif event.type == "message.send":
        if event.client_message_id is None or event.body is None:
            raise HTTPException(400, "Thiếu nội dung hoặc mã gửi tin.")
        if not manager.rate_allowed(user_id, "messages", 20):
            raise HTTPException(429, "Bạn gửi tin quá nhanh. Vui lòng thử lại sau.")
        # Deliver messages in commit order, including simultaneous sends from tabs.
        async with manager.delivery_locks[room_id]:
            saved = await run_in_threadpool(chat_operation, "send", user_id, room_id,
                                            str(event.client_message_id), event.body)
            await manager.send(connection, {"type": "message.ack", "client_message_id": str(event.client_message_id), "message": saved})
            await manager.stop_typing(connection, room_id)
            await manager.broadcast(room_id, {"type": "message.new", "message": saved})
    elif event.type == "typing.start":
        if room_id not in connection.subscriptions:
            raise HTTPException(400, "Hãy mở cuộc trò chuyện trước khi nhập.")
        # Starts arriving faster than once a second don't fan out to recipients.
        if connection.typing.get(room_id, 0) > time.monotonic() + 4:
            return
        connection.typing[room_id] = time.monotonic() + 5
        await manager.broadcast(room_id, {"type": "typing", "conversation_id": room_id,
            "user_id": user_id, "display_name": actor.full_name, "is_typing": True,
            "expires_in_ms": 5000}, typing_user=user_id)
    elif event.type == "typing.stop":
        await manager.stop_typing(connection, room_id)


@ws_router.websocket("/ws/internal-chat")
async def internal_chat_socket(websocket: WebSocket):
    allowed = {item.strip().rstrip("/") for item in get_settings().cors_origins.split(",")}
    origin = websocket.headers.get("origin")
    if origin and origin.rstrip("/") not in allowed:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    connection = None
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), 5)
        if len(raw.encode("utf-8")) > 16384:
            raise ValueError("Frame too large")
        auth = ChatAuth.model_validate_json(raw)
        payload = decode_access_token(auth.token)
        user_id = int(payload["sub"]) if payload else 0
        await run_in_threadpool(chat_operation, "actor", user_id)
        connection = ChatConnection(websocket, user_id, auth.token)
        if not manager.add(connection):
            await websocket.close(code=1008, reason="Quá nhiều kết nối.")
            return
        await manager.send(connection, {"type": "auth.ok", "user_id": user_id})
        last_check = time.monotonic()
        while connection in manager.connections:
            # Monitor even idle clients; no SQLAlchemy session lives across awaits.
            for room_id, expires in tuple(connection.typing.items()):
                if expires <= time.monotonic():
                    await manager.stop_typing(connection, room_id)
            if time.monotonic() - last_check >= 5:
                last_check = time.monotonic()
                if not await manager.check(connection):
                    break
                for room_id in tuple(connection.subscriptions):
                    await manager.check(connection, room_id)
            try:
                raw = await asyncio.wait_for(websocket.receive_text(), 1)
            except asyncio.TimeoutError:
                continue
            if len(raw.encode("utf-8")) > 16384:
                await websocket.close(code=1009)
                break
            event = None
            try:
                event = ChatEvent.model_validate_json(raw)
                await handle_event(connection, event)
            except (ValidationError, json.JSONDecodeError):
                await manager.send(connection, {"type": "error", "code": "INVALID_EVENT", "message": "Sự kiện chat không hợp lệ."})
            except HTTPException as error:
                await manager.send(connection, {"type": "error", "code": str(error.status_code),
                    "message": error.detail, "request_id": event.request_id if event else None,
                    "client_message_id": str(event.client_message_id) if event and event.client_message_id else None})
            except SQLAlchemyError:
                # SQLAlchemy exception strings can contain raw message text.
                logger.warning("Internal chat database operation failed")
                await manager.send(connection, {"type": "error", "code": "STORAGE_UNAVAILABLE",
                    "message": "Chưa lưu được tin nhắn. Vui lòng thử lại.",
                    "client_message_id": str(event.client_message_id) if event and event.client_message_id else None})
    except (ValidationError, ValueError, KeyError, TypeError, HTTPException, asyncio.TimeoutError):
        await websocket.close(code=1008, reason="Xác thực chat không hợp lệ.")
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
    finally:
        if connection:
            await manager.remove(connection)
