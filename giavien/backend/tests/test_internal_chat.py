"""PostgreSQL + REST + real ASGI WebSocket tests, using a disposable schema.

Run with INTERNAL_CHAT_TEST_POSTGRES=1 against the configured local database.
No existing application tables or accounts are modified.
"""

import os
import re
import unittest
import io
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from api.routes.internal_chat import router, ws_router
from api.routes.internal_chat_files import router as files_router
from api.routes.users import router as users_router
from core.config import get_settings
from core.internal_chat_permissions import can_chat_direct, can_use_internal_chat
from core.security import create_access_token
from db.database import get_db
from db.models.departments import Department
from db.models.internal_chat import InternalAttachment, InternalConversation, InternalMessage, InternalReadState
from db.models.users import User, UserWorkArea
from realtime.connection_manager import manager
from services.internal_chat_service import InternalChatService


@unittest.skipUnless(os.environ.get("INTERNAL_CHAT_TEST_POSTGRES") == "1", "Opt in to disposable PostgreSQL schema tests")
class InternalChatIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = "test_internal_chat_" + uuid4().hex
        assert re.fullmatch(r"test_internal_chat_[a-f0-9]{32}", cls.schema)
        cls.base_engine = create_engine(get_settings().database_url)
        with cls.base_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{cls.schema}"'))
        cls.engine = cls.base_engine.execution_options(schema_translate_map={None: cls.schema})
        cls.factory = sessionmaker(cls.engine)
        cls.tables = [Department.__table__, User.__table__, UserWorkArea.__table__,
                      InternalConversation.__table__, InternalMessage.__table__, InternalReadState.__table__, InternalAttachment.__table__]
        for table in cls.tables:
            table.create(cls.engine)
        cls.app = FastAPI()
        cls.app.include_router(router, prefix="/api")
        cls.app.include_router(files_router, prefix="/api")
        cls.app.include_router(users_router, prefix="/api")
        cls.app.include_router(ws_router)

        def test_db():
            with cls.factory() as db:
                yield db

        cls.app.dependency_overrides[get_db] = test_db
        cls.patch = patch("realtime.connection_manager.SessionLocal", cls.factory)
        cls.patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()
        with cls.base_engine.begin() as connection:
            # The only DROP target is the explicit random schema created above.
            connection.execute(text(f'DROP SCHEMA "{cls.schema}" CASCADE'))
        cls.base_engine.dispose()

    def setUp(self):
        self.file_storage = tempfile.TemporaryDirectory(prefix="chat-files-test-")
        self.storage_patch = patch("services.internal_chat_attachments.storage_root", return_value=Path(self.file_storage.name))
        self.storage_patch.start()
        manager.rates.clear()
        with self.engine.begin() as connection:
            for table in reversed(self.tables):
                connection.execute(table.delete())
        with self.factory() as db:
            db.add_all([Department(id=10, name="A", code="A"), Department(id=20, name="B", code="B")])
            db.flush()
            db.add_all([User(id=identifier, full_name=f"Person {identifier}", role="admin" if identifier == 5 else "user",
                             kpi_role_template="SPECIALIST", organization_role="SYSTEM_ADMIN" if identifier == 5 else "SPECIALIST",
                             department_id=20 if identifier == 3 else None if identifier == 6 else 10,
                             is_active=identifier != 4)
                        for identifier in range(1, 7)])
            db.commit()
        self.client_context = TestClient(self.app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.storage_patch.stop()
        self.file_storage.cleanup()
        self.assertEqual(len(manager.connections), 0)

    def headers(self, user=1):
        return {"Authorization": "Bearer " + create_access_token({"sub": str(user)})}

    def direct(self, actor=1, peer=2):
        return self.client.post("/api/internal-chat/direct", headers=self.headers(actor), json={"target_user_id": peer})

    def auth(self, ws, user):
        ws.send_json({"type": "auth", "token": create_access_token({"sub": str(user)})})
        self.assertEqual(ws.receive_json()["type"], "auth.ok")

    def event(self, ws, expected):
        for _ in range(20):
            result = ws.receive_json()
            if result["type"] == expected:
                return result
        self.fail(f"Missing {expected}")

    def test_acl_colleagues_and_conversation_guessing(self):
        room = self.direct().json()["id"]
        result = self.client.get("/api/internal-chat/colleagues", headers=self.headers()).json()
        self.assertEqual([row["id"] for row in result], [2])
        for peer in (1, 3, 4, 5, 6, 99999):
            self.assertEqual(self.direct(peer=peer).status_code, 404)
        for actor in (3, 4, 5, 6):
            response = self.client.get(f"/api/internal-chat/conversations/{room}/messages", headers=self.headers(actor))
            self.assertIn(response.status_code, (401, 403, 404))
        self.assertEqual(self.client.get("/api/internal-chat/conversations").status_code, 401)
        self.assertEqual(self.direct(actor=2, peer=1).json()["id"], room)

    def test_concurrent_direct_and_send_retries(self):
        def create():
            with self.factory() as db:
                return InternalChatService(db).create_direct(1, 2)["id"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            identifiers = list(pool.map(lambda _: create(), range(8)))
        self.assertEqual(len(set(identifiers)), 1)
        room = identifiers[0]
        client_id = str(uuid4())

        def send():
            with self.factory() as db:
                return InternalChatService(db).send(1, room, client_id, "hello")["id"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda _: send(), range(8)))
        self.assertEqual(len(set(ids)), 1)
        with self.factory() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalMessage)), 1)
            with self.assertRaises(HTTPException) as error:
                InternalChatService(db).send(1, room, client_id, "different body")
            self.assertEqual(error.exception.status_code, 409)

    def test_history_reconnect_cursor_and_monotonic_reads(self):
        room = self.direct().json()["id"]
        with self.factory() as db:
            service = InternalChatService(db)
            ids = [service.send(1, room, str(uuid4()), f"message {i}")["id"] for i in range(65)]
        url = f"/api/internal-chat/conversations/{room}/messages"
        newest = self.client.get(url, headers=self.headers(2)).json()
        self.assertEqual([row["id"] for row in newest["messages"]], ids[-30:])
        self.assertTrue(newest["has_more"])
        older = self.client.get(url, headers=self.headers(2), params={"before_id": ids[-30]}).json()
        self.assertEqual([row["id"] for row in older["messages"]], ids[-60:-30])
        missed = self.client.get(url, headers=self.headers(2), params={"after_id": ids[0], "limit": 100}).json()
        self.assertEqual([row["id"] for row in missed["messages"]], ids[1:])
        self.assertFalse(missed["has_more"])
        initially_empty = self.client.get(url, headers=self.headers(2), params={"after_id": 0}).json()
        self.assertEqual([row["id"] for row in initially_empty["messages"]], ids[:30])
        self.assertTrue(initially_empty["has_more"])
        read_url = f"/api/internal-chat/conversations/{room}/read"
        for message_id in (ids[-1], ids[0]):
            self.assertEqual(self.client.post(read_url, headers=self.headers(2), json={"last_read_message_id": message_id}).status_code, 200)
        self.assertEqual(self.client.get("/api/internal-chat/conversations", headers=self.headers(2)).json()[0]["unread_count"], 0)
        self.assertEqual(self.client.get(url, headers=self.headers(), params={"before_id": 1, "after_id": 2}).status_code, 400)

    def test_websocket_auth_typing_ack_retry_multitab_and_acl(self):
        room = self.direct().json()["id"]
        with self.client.websocket_connect("/ws/internal-chat") as a, self.client.websocket_connect("/ws/internal-chat") as b, self.client.websocket_connect("/ws/internal-chat") as tab:
            self.auth(a, 1); self.auth(b, 2); self.auth(tab, 1)
            for ws in (a, b):
                ws.send_json({"type": "subscribe", "conversation_id": room})
                self.event(ws, "subscribed")
            a.send_json({"type": "typing.start", "conversation_id": room})
            self.assertTrue(self.event(b, "typing")["is_typing"])
            client_id = str(uuid4())
            event = {"type": "message.send", "conversation_id": room, "client_message_id": client_id, "body": "<script>alert(1)</script>"}
            a.send_json(event)
            ack = self.event(a, "message.ack")
            self.assertEqual(self.event(b, "message.new")["message"]["id"], ack["message"]["id"])
            self.assertEqual(self.event(tab, "message.new")["message"]["id"], ack["message"]["id"])
            a.send_json(event)
            self.assertEqual(self.event(a, "message.ack")["message"]["id"], ack["message"]["id"])
            a.send_json({**event, "sender_id": 3})
            self.assertEqual(self.event(a, "error")["code"], "INVALID_EVENT")
        with self.client.websocket_connect("/ws/internal-chat") as outsider:
            self.auth(outsider, 3)
            outsider.send_json({"type": "subscribe", "conversation_id": room})
            self.assertEqual(self.event(outsider, "error")["code"], "404")
            outsider.send_json({"type": "message.send", "conversation_id": room, "client_message_id": str(uuid4()), "body": "forbidden"})
            self.assertEqual(self.event(outsider, "error")["code"], "404")
        with self.factory() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalMessage)), 1)

    def test_department_transfer_revokes_open_socket_and_rest(self):
        room = self.direct().json()["id"]
        with self.client.websocket_connect("/ws/internal-chat") as ws:
            self.auth(ws, 1)
            ws.send_json({"type": "subscribe", "conversation_id": room}); self.event(ws, "subscribed")
            response = self.client.patch("/api/users/1", headers=self.headers(5), json={"department_id": 20})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.event(ws, "access.revoked")["conversation_id"], room)
            self.assertEqual(self.client.get(f"/api/internal-chat/conversations/{room}/messages", headers=self.headers()).status_code, 404)
            self.assertEqual(self.client.get("/api/internal-chat/conversations", headers=self.headers(2)).json(), [])
        with self.factory() as db:
            self.assertIsNotNone(db.get(InternalConversation, room))

    def test_invalid_origin_token_expiry_and_inactive(self):
        from starlette.websockets import WebSocketDisconnect
        from jose import jwt
        settings = get_settings()
        expired = jwt.encode({"sub": "1", "exp": 1}, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
        for token in ("bad-token", expired, create_access_token({"sub": "not-an-int"}), create_access_token({"sub": "4"})):
            with self.client.websocket_connect("/ws/internal-chat") as ws:
                ws.send_json({"type": "auth", "token": token})
                with self.assertRaises(WebSocketDisconnect) as error:
                    ws.receive_json()
                self.assertEqual(error.exception.code, 1008)
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect("/ws/internal-chat", headers={"origin": "https://outside.invalid"}):
                pass

    def test_locking_account_revokes_socket_and_preserves_history(self):
        from starlette.websockets import WebSocketDisconnect
        room = self.direct().json()["id"]
        with self.factory() as db:
            InternalChatService(db).send(1, room, str(uuid4()), "keep this history")
        self.assertEqual(self.client.delete("/api/users/1/hard", headers=self.headers(5)).status_code, 409)
        with self.client.websocket_connect("/ws/internal-chat") as ws:
            self.auth(ws, 1)
            self.assertEqual(self.client.delete("/api/users/1", headers=self.headers(5)).status_code, 200)
            self.event(ws, "access.revoked")
            with self.assertRaises(WebSocketDisconnect):
                ws.receive_json()
        with self.factory() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalMessage)), 1)

    def test_typing_expires_and_invalid_payload_rate_limit(self):
        room = self.direct().json()["id"]
        with self.client.websocket_connect("/ws/internal-chat") as a, self.client.websocket_connect("/ws/internal-chat") as b:
            self.auth(a, 1); self.auth(b, 2)
            for ws in (a, b):
                ws.send_json({"type": "subscribe", "conversation_id": room}); self.event(ws, "subscribed")
            a.send_json({"type": "typing.start", "conversation_id": room})
            self.assertTrue(self.event(b, "typing")["is_typing"])
            # Move the server's transient typing expiry into the past.
            self.client.portal.call(lambda: [c.typing.update({room: 0}) for c in manager.connections if c.user_id == 1])
            self.assertFalse(self.event(b, "typing")["is_typing"])
            for body in ("", " " * 5, "x" * 2001, "null\x00body"):
                a.send_json({"type": "message.send", "conversation_id": room, "client_message_id": str(uuid4()), "body": body})
                self.assertEqual(self.event(a, "error")["code"], "INVALID_EVENT")
            with patch.object(manager, "rate_allowed", return_value=False):
                a.send_json({"type": "heartbeat"})
                self.assertEqual(self.event(a, "error")["code"], "429")

    def test_read_cannot_target_another_conversation(self):
        room = self.direct().json()["id"]
        with self.factory() as db:
            db.add(User(id=7, full_name="Another", role="user", kpi_role_template="SPECIALIST", is_active=True, department_id=10)); db.commit()
            service = InternalChatService(db)
            other = service.create_direct(1, 7)["id"]
            foreign_id = service.send(1, other, str(uuid4()), "secret")["id"]
        response = self.client.post(f"/api/internal-chat/conversations/{room}/read", headers=self.headers(2), json={"last_read_message_id": foreign_id})
        self.assertEqual(response.status_code, 400)

    def upload(self, room, files=None, client_id=None, user=1, body=""):
        return self.client.post(f"/api/internal-chat/conversations/{room}/attachments", headers=self.headers(user),
            data={"client_message_id": client_id or str(uuid4()), "body": body},
            files=[("files", item) for item in (files or [("report.txt", b"Hello office", "text/plain")])])

    def test_files_upload_realtime_history_preview_and_download_acl(self):
        room = self.direct().json()["id"]
        with self.client.websocket_connect("/ws/internal-chat") as recipient:
            self.auth(recipient, 2)
            result = self.upload(room)
            self.assertEqual(result.status_code, 200, result.text)
            saved = result.json()["message"]
            self.assertEqual(self.event(recipient, "message.new")["message"], saved)
        attachment = saved["attachments"][0]
        base = f"/api/internal-chat/attachments/{attachment['id']}"
        response = self.client.get(base + "/download", headers=self.headers(2))
        self.assertEqual(response.content, b"Hello office")
        self.assertIn("attachment;", response.headers["content-disposition"])
        self.assertEqual(response.headers["cache-control"], "no-store")
        preview = self.client.get(base + "/preview", headers=self.headers(2))
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(preview.json()["text"], "Hello office")
        history = self.client.get(f"/api/internal-chat/conversations/{room}/messages", headers=self.headers(2)).json()
        self.assertEqual(history["messages"][0]["attachments"], saved["attachments"])
        self.assertNotIn("storage_key", attachment)
        for actor in (3, 4, 5):
            expected = 401 if actor == 4 else 403 if actor == 5 else 404
            self.assertEqual(self.client.get(base + "/download", headers=self.headers(actor)).status_code, expected)
            self.assertEqual(self.client.get(base + "/preview", headers=self.headers(actor)).status_code, expected)
        self.assertEqual(self.client.get(base + "/download").status_code, 401)
        with self.factory() as db:
            db.get(User, 2).department_id = 20
            db.commit()
        self.assertEqual(self.client.get(base + "/download", headers=self.headers()).status_code, 404)

    def test_shared_files_search_pagination_and_old_history(self):
        room = self.direct().json()["id"]
        first = self.upload(room, [("Report.txt", b"Old document", "text/plain"),
                                   ("literal%_name.txt", b"Literal filename", "text/plain")]).json()["message"]
        latest = self.upload(room, [("report.csv", b"name,value\nA,1", "text/csv")], user=2).json()["message"]
        with self.factory() as db:
            for index in range(55):
                InternalChatService(db).send(1, room, str(uuid4()), f"Later message {index}")
        url = f"/api/internal-chat/conversations/{room}/attachments"
        get = lambda **params: self.client.get(url, params=params, headers=self.headers(2))
        response = get(limit=1)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        page = response.json()
        self.assertEqual(page["files"][0]["id"], latest["attachments"][0]["id"])
        self.assertEqual(page["files"][0]["sender_id"], 2)
        self.assertEqual(page["files"][0]["sender_name"], "Person 2")
        self.assertTrue(page["files"][0]["created_at"])
        self.assertNotIn("storage_key", page["files"][0])
        self.assertTrue(page["has_more"])
        next_page = get(limit=2, before_id=page["next_before_id"]).json()
        self.assertEqual({item["id"] for item in next_page["files"]}, {a["id"] for a in first["attachments"]})
        self.assertFalse(next_page["has_more"])
        self.assertIsNone(next_page["next_before_id"])
        self.assertEqual(len(get(q="REPORT").json()["files"]), 2)
        self.assertEqual([f["filename"] for f in get(q="%_").json()["files"]], ["literal%_name.txt"])
        self.assertEqual([f["filename"] for f in get(file_type="csv").json()["files"]], ["report.csv"])
        self.assertEqual(get(q="missing").json()["files"], [])
        self.assertEqual(get(file_type="png").status_code, 422)
        self.assertEqual(get(limit=101).status_code, 422)
        with self.factory() as db:
            item = db.get(InternalAttachment, first["attachments"][0]["id"])
            from datetime import datetime, timezone
            item.deleted_at = datetime.now(timezone.utc)
            db.commit()
        self.assertEqual(len(get().json()["files"]), 2)
        self.assertEqual(get(q="Report", file_type="txt").json()["files"], [])

    def test_shared_files_enforces_membership_and_current_department(self):
        room = self.direct().json()["id"]
        self.assertEqual(self.upload(room).status_code, 200)
        with self.factory() as db:
            db.add(User(id=7, full_name="Same department outsider", role="user",
                        kpi_role_template="SPECIALIST", is_active=True, department_id=10))
            db.commit()
            other = InternalChatService(db).create_direct(1, 7)["id"]
        self.assertEqual(self.upload(other, [("private.txt", b"Other conversation", "text/plain")]).status_code, 200)
        url = f"/api/internal-chat/conversations/{room}/attachments"
        self.assertEqual(self.client.get(url).status_code, 401)
        for actor, expected in ((3, 404), (4, 401), (5, 403), (6, 403), (7, 404)):
            self.assertEqual(self.client.get(url, headers=self.headers(actor)).status_code, expected)
        listed = self.client.get(url, headers=self.headers(2)).json()["files"]
        self.assertEqual([f["filename"] for f in listed], ["report.txt"])
        with self.factory() as db:
            db.get(User, 2).department_id = 20
            db.commit()
        self.assertEqual(self.client.get(url, headers=self.headers()).status_code, 404)

    def test_files_reject_images_spoofed_office_binary_and_empty(self):
        room = self.direct().json()["id"]
        for name, data in (("photo.png", b"\x89PNG\r\n"), ("fake.docx", b"\x89PNG\r\n"),
                           ("fake.pdf", b"%PDF-1.7\nnot a real PDF\n%%EOF"), ("binary.txt", b"hello\x00world"),
                           ("empty.txt", b"")):
            result = self.upload(room, [(name, data, "application/octet-stream")])
            self.assertIn(result.status_code, (400, 415, 422), result.text)
        with self.factory() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalMessage)), 0)
        self.assertEqual(list(Path(self.file_storage.name).iterdir()), [])

    def test_files_total_upload_limit_and_atomic_batch(self):
        room = self.direct().json()["id"]
        with patch("services.internal_chat_attachments.MAX_UPLOAD_BYTES", 10):
            self.assertEqual(self.upload(room, [("a.txt", b"123456", "text/plain"), ("b.txt", b"12345", "text/plain")]).status_code, 413)
            self.assertEqual(self.upload(room, [("a.txt", b"12345", "text/plain"), ("b.txt", b"12345", "text/plain")]).status_code, 200)
        with self.factory() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalMessage)), 1)
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalAttachment)), 2)
        self.assertEqual(len(list(Path(self.file_storage.name).iterdir())), 2)

    def test_files_idempotent_retry_and_uuid_conflict_with_text(self):
        room = self.direct().json()["id"]
        identifier = str(uuid4())
        first = self.upload(room, client_id=identifier).json()["message"]
        second = self.upload(room, client_id=identifier)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(first, second.json()["message"])
        changed = self.upload(room, [("report.txt", b"different", "text/plain")], identifier)
        self.assertEqual(changed.status_code, 409)
        with self.factory() as db:
            with self.assertRaises(HTTPException) as error:
                InternalChatService(db).send(1, room, identifier, first["body"])
            self.assertEqual(error.exception.status_code, 409)
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalMessage)), 1)
        self.assertEqual(len(list(Path(self.file_storage.name).iterdir())), 1)

    def test_files_over_one_gb_prunes_to_200mb_and_preserves_text(self):
        room = self.direct().json()["id"]
        uploaded = [self.upload(room, [(f"{index}.txt", b"content", "text/plain")]).json()["message"] for index in range(3)]
        with self.factory() as db:
            attachments = list(db.scalars(select(InternalAttachment).order_by(InternalAttachment.id)))
            for item, size in zip(attachments, (450_000_000, 450_000_000, 100_000_000)):
                item.size_bytes = size
            keys = [item.storage_key for item in attachments]
            db.commit()
        # Exactly 1 GB does not trigger eviction.
        from services.internal_chat_attachments import enforce_retention
        cache = Path(self.file_storage.name) / "previews"
        cache.mkdir()
        (cache / (keys[0] + ".pdf")).write_bytes(b"cached preview")
        with self.factory() as db:
            self.assertEqual(enforce_retention(db, room), 0)
            db.rollback()
        self.assertTrue(all((Path(self.file_storage.name) / key).exists() for key in keys))
        with self.client.websocket_connect("/ws/internal-chat") as peer:
            self.auth(peer, 2)
            newest = self.upload(room, [("new.txt", b"new", "text/plain")])
            self.assertEqual(newest.status_code, 200, newest.text)
            pruned = self.event(peer, "attachments.pruned")
            self.assertEqual(pruned["through_id"], uploaded[1]["attachments"][0]["id"])
            self.event(peer, "message.new")
        with self.factory() as db:
            live = list(db.scalars(select(InternalAttachment).where(InternalAttachment.deleted_at.is_(None))))
            self.assertEqual(len(live), 2)
            self.assertLessEqual(sum(item.size_bytes for item in live), 200_000_000)
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalMessage)), 4)
        for key in keys[:2]:
            self.assertFalse((Path(self.file_storage.name) / key).exists())
        self.assertFalse((cache / (keys[0] + ".pdf")).exists())
        self.assertTrue((Path(self.file_storage.name) / keys[2]).exists())
        expired = uploaded[0]["attachments"][0]["id"]
        for action in ("preview", "download"):
            self.assertEqual(self.client.get(f"/api/internal-chat/attachments/{expired}/{action}", headers=self.headers(2)).status_code, 410)
        rooms = self.client.get("/api/internal-chat/conversations", headers=self.headers(2)).json()
        self.assertEqual(rooms[0]["attachments_pruned_through_id"], pruned["through_id"])

    def test_files_office_and_csv_previews_render_literal_text(self):
        from docx import Document
        from docx.shared import Pt, RGBColor
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from pypdf import PdfReader
        room = self.direct().json()["id"]
        word = io.BytesIO()
        document = Document()
        paragraph = document.add_paragraph()
        run = paragraph.add_run("Báo cáo tiếng Việt – <script>literal text</script>")
        run.font.name = "Times New Roman"
        run.font.size = Pt(16)
        run.font.bold = True
        run.font.color.rgb = RGBColor(128, 0, 0)
        document.sections[0].page_width = 7_560_000
        document.save(word)
        excel = io.BytesIO()
        workbook = Workbook()
        workbook.active.title = "First"
        workbook.active.append(["Name", "Value"])
        workbook.active.append(["Alice", 42])
        workbook.active["A1"].font = Font(name="Arial", size=16, bold=True)
        workbook.active["A1"].fill = PatternFill("solid", fgColor="FFFF00")
        workbook.create_sheet("Second").append(["Other sheet"])
        workbook.save(excel)
        for filename, content in (("office.docx", word.getvalue()), ("office.xlsx", excel.getvalue()),
                                  ("office.csv", b"Name,Value\nAlice,42")):
            sent = self.upload(room, [(filename, content, "application/octet-stream")])
            self.assertEqual(sent.status_code, 200, sent.text)
            identifier = sent.json()["message"]["attachments"][0]["id"]
            result = self.client.get(f"/api/internal-chat/attachments/{identifier}/preview", headers=self.headers(2))
            self.assertEqual(result.status_code, 200, result.text)
            if filename.endswith(".csv"):
                self.assertEqual(result.json()["rows"][1][1], "42")
            else:
                self.assertIn("application/pdf", result.headers["content-type"])
                pdf = PdfReader(io.BytesIO(result.content))
                content = "\n".join(page.extract_text() or "" for page in pdf.pages)
                if filename.endswith(".docx"):
                    self.assertIn("Báo cáo tiếng Việt", content)
                    self.assertIn("<script>literal text</script>", content)
                    self.assertAlmostEqual(float(pdf.pages[0].mediabox.width), 595.28, delta=1)
                    fonts = pdf.pages[0]["/Resources"]["/Font"].values()
                    self.assertTrue(any("TimesNewRoman" in str(font.get_object().get("/BaseFont", "")) for font in fonts))
                else:
                    self.assertIn("Alice", content)
                    self.assertIn("Other sheet", content)
                # Cache must return the exact same rendered PDF, not another export.
                again = self.client.get(f"/api/internal-chat/attachments/{identifier}/preview", headers=self.headers(2))
                self.assertEqual(again.content, result.content)

    def test_files_concurrent_sends_preserve_quota_and_cleanup_retry(self):
        from starlette.datastructures import UploadFile
        from services.internal_chat_attachments import purge_deleted, save_upload
        room = self.direct().json()["id"]

        def send(index):
            with self.factory() as db:
                return save_upload(db, 1 if index % 2 else 2, room, str(uuid4()), "",
                    [UploadFile(io.BytesIO(b"12345678"), filename=f"{index}.txt")])

        with patch("services.internal_chat_attachments.CONVERSATION_LIMIT_BYTES", 30), patch("services.internal_chat_attachments.RETENTION_TARGET_BYTES", 10):
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(send, range(4)))
        self.assertTrue(any(item["removed_through_id"] for item in results))
        with self.factory() as db:
            live = db.scalar(select(func.sum(InternalAttachment.size_bytes)).where(InternalAttachment.deleted_at.is_(None)))
            self.assertEqual(live, 8)
            with patch.object(Path, "unlink", side_effect=PermissionError("download handle open")):
                purge_deleted(db)
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalAttachment).where(InternalAttachment.storage_purged.is_(True))), 0)
            purge_deleted(db)
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalAttachment).where(InternalAttachment.storage_purged.is_(True))), 3)

    def test_files_failed_transaction_keeps_old_files_and_cleans_new_upload(self):
        from starlette.datastructures import UploadFile
        from services.internal_chat_attachments import enforce_retention, save_upload
        room = self.direct().json()["id"]
        for index in range(3):
            self.assertEqual(self.upload(room, [(f"{index}.txt", b"12345678", "text/plain")]).status_code, 200)
        original_paths = set(Path(self.file_storage.name).iterdir())

        def fail_after_pruning(db, identifier):
            self.assertTrue(enforce_retention(db, identifier))
            raise RuntimeError("Simulated failure before commit")

        with patch("services.internal_chat_attachments.CONVERSATION_LIMIT_BYTES", 30), patch("services.internal_chat_attachments.RETENTION_TARGET_BYTES", 10), patch("services.internal_chat_attachments.enforce_retention", side_effect=fail_after_pruning):
            with self.factory() as db, self.assertRaises(RuntimeError):
                save_upload(db, 1, room, str(uuid4()), "", [UploadFile(io.BytesIO(b"12345678"), filename="new.txt")])
        self.assertEqual(set(Path(self.file_storage.name).iterdir()), original_paths)
        with self.factory() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalAttachment).where(InternalAttachment.deleted_at.is_not(None))), 0)
            self.assertEqual(db.scalar(select(func.count()).select_from(InternalMessage)), 3)

    def test_files_pdf_preview_preserves_original_bytes_and_all_pages(self):
        from pypdf import PdfReader, PdfWriter
        room = self.direct().json()["id"]
        pdf = io.BytesIO()
        writer = PdfWriter()
        for _ in range(12):
            writer.add_blank_page(width=200, height=300)
        writer.write(pdf)
        for filename, data in (("office.pdf", pdf.getvalue()),):
            sent = self.upload(room, [(filename, data, "application/octet-stream")])
            self.assertEqual(sent.status_code, 200, sent.text)
            identifier = sent.json()["message"]["attachments"][0]["id"]
            url = f"/api/internal-chat/attachments/{identifier}"
            response = self.client.get(url + "/preview", headers=self.headers())
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.content, data)
            self.assertEqual(len(PdfReader(io.BytesIO(response.content)).pages), 12)
        self.assertEqual(self.client.get(url + "/download", headers=self.headers()).content, pdf.getvalue())

    def test_files_powerpoint_preview_preserves_slide_size_and_vietnamese(self):
        from pypdf import PdfReader
        room = self.direct().json()["id"]
        content = (Path(__file__).parent / "fixtures/chat-preview.pptx").read_bytes()
        sent = self.upload(room, [("slides.pptx", content, "application/octet-stream")])
        self.assertEqual(sent.status_code, 200, sent.text)
        identifier = sent.json()["message"]["attachments"][0]["id"]
        url = f"/api/internal-chat/attachments/{identifier}"
        result = self.client.get(url + "/preview", headers=self.headers(2))
        self.assertEqual(result.status_code, 200, result.text[:300])
        pdf = PdfReader(io.BytesIO(result.content))
        self.assertEqual(len(pdf.pages), 1)
        self.assertAlmostEqual(float(pdf.pages[0].mediabox.width), 720, delta=1)
        self.assertAlmostEqual(float(pdf.pages[0].mediabox.height), 540, delta=1)
        self.assertIn("Báo cáo Office slide", pdf.pages[0].extract_text())
        self.assertEqual(self.client.get(url + "/download", headers=self.headers()).content, content)

    def test_files_missing_font_is_reported_without_substitution(self):
        from docx import Document
        room = self.direct().json()["id"]
        document = Document()
        document.add_paragraph().add_run("Vietnamese document").font.name = "MissingFontForChatPreview123"
        buffer = io.BytesIO()
        document.save(buffer)
        sent = self.upload(room, [("missing-font.docx", buffer.getvalue(), "application/octet-stream")])
        identifier = sent.json()["message"]["attachments"][0]["id"]
        result = self.client.get(f"/api/internal-chat/attachments/{identifier}/preview", headers=self.headers())
        self.assertEqual(result.status_code, 422)
        self.assertIn("MissingFontForChatPreview123", result.json()["detail"])


if __name__ == "__main__":
    unittest.main()
