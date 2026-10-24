"""Private attachment storage, transactional retention, and bounded previews."""

import hashlib
import json
import logging
import os
import subprocess
import sys
import shutil
import signal
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select

from core.config import get_settings
from db.models.internal_chat import InternalAttachment as Attachment, InternalConversation as Conversation, InternalMessage as Message
from services.internal_chat_documents import TYPES, validate_document
from services.internal_chat_service import InternalChatService, message_out, timestamp

# Decimal MB/GB, matching the product limits shown in the UI.
MAX_UPLOAD_BYTES = 100_000_000
CONVERSATION_LIMIT_BYTES = 1_000_000_000
RETENTION_TARGET_BYTES = 200_000_000
MAX_FILES = 20
logger = logging.getLogger(__name__)
office_export_lock = threading.Lock()
PREVIEW_CACHE_BYTES = 200_000_000


def preview_root():
    return storage_root() / "previews"


def preview_pdf_path(key):
    blob_path(key)  # validate the server-generated key
    return preview_root() / (key + ".pdf")


def trim_preview_cache(keep=None):
    files = []
    for path in preview_root().glob("*.pdf"):
        try:
            stat = path.stat()
            files.append((stat.st_mtime, stat.st_size, path))
        except OSError:
            continue
    total = sum(size for _, size, _ in files)
    for _, size, path in sorted(files):
        if total <= PREVIEW_CACHE_BYTES:
            break
        if path == keep:
            continue
        try:
            path.unlink(missing_ok=True)
            total -= size
        except OSError:
            continue


def storage_root():
    root = get_settings().storage_dir / "internal-chat"
    root.mkdir(parents=True, exist_ok=True)
    return root


def blob_path(key):
    # Only server-generated UUIDs can become filesystem paths.
    if str(UUID(key)) != key:
        raise ValueError("Invalid storage key")
    return storage_root() / key


def attachment_out(item):
    return {"id": item.id, "filename": item.original_filename, "size_bytes": item.size_bytes,
            "extension": item.extension, "media_type": item.media_type,
            "deleted_at": timestamp(item.deleted_at)}


def safe_filename(filename):
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or len(name) > 240 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise HTTPException(400, "Tên tệp không hợp lệ hoặc quá dài.")
    if Path(name).suffix.lower() not in TYPES:
        raise HTTPException(415, "Chỉ nhận PDF, DOCX, XLSX, PPTX, TXT và CSV; không nhận ảnh.")
    return name


def stage_files(files):
    if not files or len(files) > MAX_FILES:
        raise HTTPException(400, f"Chọn từ 1 đến {MAX_FILES} tệp mỗi lần gửi.")
    staged = []
    total = 0
    try:
        for upload in files:
            filename = safe_filename(upload.filename)
            extension = Path(filename).suffix.lower()
            key = str(uuid4())
            item = {"original_filename": filename, "storage_key": key, "extension": extension,
                    "media_type": TYPES[extension], "size_bytes": 0, "sha256": ""}
            staged.append(item)
            digest = hashlib.sha256()
            upload.file.seek(0)
            with blob_path(key).open("xb") as target:
                while chunk := upload.file.read(1024 * 1024):
                    total += len(chunk)
                    item["size_bytes"] += len(chunk)
                    if total > MAX_UPLOAD_BYTES:
                        raise HTTPException(413, "Tổng tệp mỗi lần gửi tối đa 100 MB.")
                    digest.update(chunk)
                    target.write(chunk)
            if item["size_bytes"] == 0:
                raise HTTPException(400, "Không gửi được tệp rỗng.")
            item["sha256"] = digest.hexdigest()
            try:
                validate_document(blob_path(key), extension)
                if extension == ".pdf":
                    run_document_worker(blob_path(key), extension, validate=True)
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(415, f"Tệp {filename} không đúng định dạng, bị hỏng hoặc không được hỗ trợ.") from None
        return staged
    except BaseException:
        discard_staged(staged)
        raise


def discard_staged(staged):
    for item in staged:
        try:
            blob_path(item["storage_key"]).unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove a staged internal chat file")


def save_upload(db, user_id, room_id, client_id, caption, files):
    service = InternalChatService(db)
    service.access(user_id, room_id)
    body = caption.strip() or "Đã gửi tệp đính kèm."
    if len(body) > 2000 or "\x00" in body:
        raise HTTPException(400, "Nội dung tin nhắn không hợp lệ.")
    # Release the read transaction before disk I/O / document inspection.
    db.rollback()
    staged = stage_files(files)
    committed = False
    try:
        # Same lock order as text sends: serialize the whole room's commits.
        db.execute(select(Conversation.id).where(Conversation.id == room_id).with_for_update())
        _, _, room = service.access(user_id, room_id)
        existing = db.scalar(select(Message).where(Message.sender_id == user_id, Message.client_message_id == client_id))
        if existing:
            signature = lambda item: (item.original_filename, item.size_bytes, item.sha256)
            incoming = [(item["original_filename"], item["size_bytes"], item["sha256"]) for item in staged]
            if (existing.conversation_id != room_id or existing.body != body
                    or [signature(item) for item in existing.attachments] != incoming):
                raise HTTPException(409, "Mã gửi tin đã được dùng cho nội dung khác.")
            saved = message_out(existing)
            db.rollback()
            return {"message": saved, "removed_through_id": 0}
        # ON CONFLICT also handles the same UUID racing in a different room.
        from sqlalchemy.dialects.postgresql import insert
        message_id = db.scalar(insert(Message).values(conversation_id=room_id, sender_id=user_id,
            client_message_id=client_id, body=body).on_conflict_do_nothing(
                constraint="uq_chat_sender_client_message").returning(Message.id))
        if message_id is None:
            raise HTTPException(409, "Mã gửi tin đã được dùng. Vui lòng gửi lại với mã mới.")
        for item in staged:
            db.add(Attachment(message_id=message_id, **item))
        db.flush()
        removed = enforce_retention(db, room_id)
        message = db.get(Message, message_id)
        room.last_message_at = message.created_at
        db.commit()
        committed = True
        return {"message": message_out(message), "removed_through_id": removed}
    except BaseException:
        db.rollback()
        raise
    finally:
        if not committed:
            discard_staged(staged)


def enforce_retention(db, room_id):
    criteria = (Message.conversation_id == room_id, Attachment.deleted_at.is_(None))
    total = db.scalar(select(func.coalesce(func.sum(Attachment.size_bytes), 0)).join(
        Message, Message.id == Attachment.message_id).where(*criteria))
    removed = 0
    if total > CONVERSATION_LIMIT_BYTES:
        now = datetime.now(timezone.utc)
        rows = db.scalars(select(Attachment).join(Message, Message.id == Attachment.message_id).where(
            *criteria).order_by(Attachment.id).execution_options(yield_per=200))
        try:
            for item in rows:
                if total <= RETENTION_TARGET_BYTES:
                    break
                item.deleted_at = now
                total -= item.size_bytes
                removed = item.id
        finally:
            rows.close()
    return removed


def get_attachment(db, user_id, attachment_id):
    item = db.get(Attachment, attachment_id)
    if not item:
        raise HTTPException(404, "Không tìm thấy tệp.")
    message = db.get(Message, item.message_id)
    InternalChatService(db).access(user_id, message.conversation_id)
    if item.deleted_at:
        raise HTTPException(410, "Tệp đã được xóa do cuộc trò chuyện vượt giới hạn lưu trữ.")
    path = blob_path(item.storage_key)
    if not path.is_file():
        raise HTTPException(404, "Tệp không còn trong kho lưu trữ.")
    return item, path


def run_document_worker(path, extension, sheet=0, *, validate=False):
    script = Path(__file__).with_name("internal_chat_documents.py")
    args = [sys.executable, str(script), str(path), extension, str(sheet)]
    if validate:
        args.append("validate")
    try:
        result = subprocess.run(args, capture_output=True, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        if result.returncode or len(result.stdout) > 1_000_000:
            raise ValueError("Worker failed")
        preview = json.loads(result.stdout)
        if preview.get("error"):
            raise ValueError("Unsupported document")
        return preview
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise HTTPException(422, "Không thể đọc tài liệu này trong giới hạn xử lý. Bạn có thể tải tệp gốc.") from None


def render_office_pdf(path, extension, key):
    from services.internal_chat_render import choose_engine, find_libreoffice
    destination = preview_pdf_path(key)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file():
        os.utime(destination, None)
        return destination
    settings = get_settings()
    timeout = max(15, min(settings.chat_preview_timeout_seconds, 180))
    if not office_export_lock.acquire(timeout=timeout):
        raise HTTPException(503, "Đang tạo bản xem trước tài liệu khác. Vui lòng thử lại.")
    try:
        if destination.is_file():
            return destination
        libreoffice = find_libreoffice(settings.chat_libreoffice_path)
        engine = choose_engine(settings.chat_office_engine, extension, libreoffice)
        if not engine:
            raise HTTPException(503, "Máy chủ cần Microsoft Office trên Windows hoặc LibreOffice để xem trước đúng định dạng.")
        # A dedicated working folder / Office profile keeps concurrent exports
        # isolated and prevents writing into the original attachment.
        with tempfile.TemporaryDirectory(prefix="render-", dir=storage_root()) as folder:
            work = Path(folder).resolve()
            source = work / ("document" + extension)
            shutil.copyfile(path, source)
            command = [sys.executable, str(Path(__file__).with_name("internal_chat_render.py")),
                str(source), extension, str(work), engine, libreoffice or ""]
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                start_new_session=os.name != "nt")
            try:
                stdout, _ = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                if os.name == "nt":
                    process.kill()  # Job Object closes and terminates its Office children.
                else:
                    os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
                raise HTTPException(422, "Tài liệu quá phức tạp để xem trước trong thời gian cho phép.") from None
            try:
                result = json.loads(stdout)
            except ValueError:
                result = {}
            if result.get("error") == "MISSING_FONTS":
                names = ", ".join(str(name) for name in result.get("fonts", [])[:8])
                raise HTTPException(422, "Máy chủ thiếu phông chữ của tài liệu: " + names + ". Cần cài đúng phông để giữ định dạng.")
            if result.get("error") == "EXTERNAL_CONTENT":
                raise HTTPException(422, "Tài liệu có nội dung liên kết từ bên ngoài. Hãy nhúng nội dung vào tệp trước khi xem trước.")
            output = work / "document.pdf"
            if process.returncode or not result.get("ok") or not output.is_file():
                logger.warning("Office preview failed at %s (HRESULT %s)", result.get("stage", "worker"), result.get("hresult", "unknown"))
                raise HTTPException(422, "Chưa xuất được bản xem trước đúng định dạng. Vui lòng thử lại hoặc tải tệp gốc.")
            os.replace(output, destination)
        trim_preview_cache(keep=destination)
        return destination
    finally:
        office_export_lock.release()


def preview_attachment(db, user_id, attachment_id, sheet=0):
    item, path = get_attachment(db, user_id, attachment_id)
    extension, key = item.extension, item.storage_key
    db.rollback()
    if extension == ".pdf":
        result = {"kind": "pdf", "path": path}
    elif extension in {".docx", ".xlsx", ".pptx"}:
        result = {"kind": "pdf", "path": render_office_pdf(path, extension, key)}
    else:
        result = run_document_worker(path, extension, sheet)
    # Permissions / retention can change while the child process is running.
    get_attachment(db, user_id, attachment_id)
    return result


def purge_deleted(db):
    """Retry physical deletion; the tombstone is committed before removing bytes."""
    for item in db.scalars(select(Attachment).where(
            Attachment.deleted_at.is_not(None), Attachment.storage_purged.is_(False)).limit(200)):
        try:
            blob_path(item.storage_key).unlink(missing_ok=True)
            preview_pdf_path(item.storage_key).unlink(missing_ok=True)
            item.storage_purged = True
        except OSError:
            # Windows may still have a download handle open. Retry next cycle.
            logger.warning("Internal chat file deletion will be retried")
    db.commit()


def cleanup_storage(factory=None):
    if factory is None:
        from db.database import SessionLocal
        factory = SessionLocal
    with factory() as db:
        purge_deleted(db)
        trim_preview_cache()
        # Crash leftovers never become public. Only remove unreferenced UUIDs
        # older than a day, keeping all in-flight uploads safely out of scope.
        cutoff = datetime.now(timezone.utc).timestamp() - timedelta(days=1).total_seconds()
        for path in storage_root().iterdir():
            try:
                if path.is_file() and path.stat().st_mtime < cutoff:
                    key = str(UUID(path.name))
                    if key == path.name and not db.scalar(select(Attachment.id).where(Attachment.storage_key == key)):
                        path.unlink(missing_ok=True)
            except (ValueError, OSError):
                continue
        for path in preview_root().glob("*.pdf"):
            try:
                key = str(UUID(path.stem))
                row = db.scalar(select(Attachment).where(Attachment.storage_key == key))
                if not row or row.deleted_at or path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
            except (ValueError, OSError):
                continue
