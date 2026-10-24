"""Authenticated multipart uploads and private document access."""

import asyncio
import os
from urllib.parse import quote
from uuid import UUID
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.background import BackgroundTask

from core.deps import get_current_user
from db.database import get_db
from db.models.users import User
from realtime.connection_manager import manager
from services.internal_chat_service import InternalChatService
from services.internal_chat_attachments import (
    MAX_FILES, MAX_UPLOAD_BYTES, cleanup_storage, get_attachment, preview_attachment, save_upload,
)

router = APIRouter(prefix="/internal-chat", tags=["internal-chat-files"])
upload_slots = asyncio.Semaphore(2)
preview_slots = asyncio.Semaphore(2)


@router.get("/conversations/{conversation_id}/attachments")
def shared_files(conversation_id: int, q: str = Query("", max_length=160),
                 file_type: Literal["pdf", "docx", "xlsx", "pptx", "txt", "csv"] | None = None,
                 before_id: int | None = Query(None, gt=0), limit: int = Query(30, ge=1, le=100),
                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    from fastapi.responses import JSONResponse
    data = InternalChatService(db).shared_files(user.id, conversation_id, q, file_type, before_id, limit)
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


class BodyTooLarge(MultiPartException):
    pass


class LimitedMultipartParser(MultiPartParser):
    async def parse(self):
        try:
            return await super().parse()
        except BaseException:
            # Also close spooled files on disconnect/cancellation, which older
            # Starlette versions don't handle in their MultiPartException branch.
            for file in self._files_to_close_on_error:
                file.close()
            raise


async def bounded_stream(request):
    count = 0
    async for chunk in request.stream():
        count += len(chunk)
        # Extra room is only for multipart headers; file bytes have their own cap.
        if count > MAX_UPLOAD_BYTES + 1_000_000:
            raise BodyTooLarge("Tổng tệp mỗi lần gửi tối đa 100 MB.")
        yield chunk


@router.post("/conversations/{conversation_id}/attachments")
async def upload(conversation_id: int, request: Request, background: BackgroundTasks,
                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    user_id = user.id
    await run_in_threadpool(InternalChatService(db).access, user_id, conversation_id)
    db.rollback()
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        raise HTTPException(415, "Yêu cầu gửi tệp dạng multipart/form-data.")
    try:
        length = int(request.headers.get("content-length", "0"))
    except ValueError:
        raise HTTPException(400, "Kích thước yêu cầu không hợp lệ.") from None
    if length > MAX_UPLOAD_BYTES + 1_000_000:
        raise HTTPException(413, "Tổng tệp mỗi lần gửi tối đa 100 MB.")
    if upload_slots.locked() or not manager.rate_allowed(user_id, "uploads", 5, 60):
        raise HTTPException(429, "Đang có nhiều tệp được gửi. Vui lòng thử lại sau.")
    async with upload_slots:
        try:
            form = await LimitedMultipartParser(request.headers, bounded_stream(request),
                max_files=MAX_FILES, max_fields=2).parse()
        except BodyTooLarge:
            raise HTTPException(413, "Tổng tệp mỗi lần gửi tối đa 100 MB.") from None
        except MultiPartException:
            raise HTTPException(400, "Dữ liệu gửi tệp không hợp lệ hoặc quá nhiều tệp.") from None
        try:
            if set(form.keys()) - {"files", "client_message_id", "body"}:
                raise HTTPException(400, "Trường dữ liệu không được hỗ trợ.")
            if len(form.getlist("client_message_id")) != 1 or len(form.getlist("body")) > 1:
                raise HTTPException(400, "Dữ liệu gửi tệp không hợp lệ.")
            try:
                client_id = str(UUID(form.get("client_message_id", "")))
            except (ValueError, TypeError, AttributeError):
                raise HTTPException(400, "Thiếu mã gửi tệp hợp lệ.") from None
            caption = form.get("body", "")
            files = form.getlist("files")
            if not isinstance(caption, str) or any(not isinstance(item, UploadFile) for item in files):
                raise HTTPException(400, "Dữ liệu gửi tệp không hợp lệ.")
            async with manager.delivery_locks[conversation_id]:
                result = await run_in_threadpool(save_upload, db, user_id, conversation_id, client_id, caption, files)
                if result["removed_through_id"]:
                    await manager.broadcast(conversation_id, {"type": "attachments.pruned", "conversation_id": conversation_id,
                        "through_id": result["removed_through_id"]})
                await manager.broadcast(conversation_id, {"type": "message.new", "message": result["message"]})
            background.add_task(cleanup_storage, sessionmaker(db.get_bind()))
            return result
        finally:
            await form.close()


@router.get("/attachments/{attachment_id}/download")
def download(attachment_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item, path = get_attachment(db, user.id, attachment_id)
    return stream_document(path, item.original_filename, item.media_type)


def stream_document(path, filename, media_type, inline=False):
    try:
        source = path.open("rb")
    except FileNotFoundError:
        raise HTTPException(410, "Tệp đã được dọn khỏi kho lưu trữ.") from None

    def chunks():
        try:
            while chunk := source.read(64 * 1024):
                yield chunk
        finally:
            source.close()

    # Open before returning: an in-flight download may finish while retention
    # deletes older files. Windows cleanup retries once this handle closes.
    return StreamingResponse(chunks(), media_type=media_type, background=BackgroundTask(source.close),
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Content-Length": str(os.fstat(source.fileno()).st_size),
            "Content-Disposition": ("inline" if inline else "attachment") + "; filename*=utf-8''" + quote(filename, safe="")})


@router.get("/attachments/{attachment_id}/preview")
async def preview(attachment_id: int, sheet: int = Query(0, ge=0, le=29),
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if preview_slots.locked() or not manager.rate_allowed(user.id, "previews", 20, 60):
        raise HTTPException(429, "Đang xem trước nhiều tài liệu. Vui lòng thử lại sau.")
    async with preview_slots:
        from fastapi.responses import JSONResponse
        data = await run_in_threadpool(preview_attachment, db, user.id, attachment_id, sheet)
        if data.get("kind") == "pdf":
            return stream_document(data["path"], "preview.pdf", "application/pdf", inline=True)
        return JSONResponse(data, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
