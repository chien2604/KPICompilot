"""Kiểm tra ranh giới quyền và lối trả lời nhanh của chatbot Gia Viên."""

import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pypdf import PdfWriter
from schemas.tasks import TaskCreate
from services.chatbot_knowledge_service import ChatbotKnowledgeService, authorized_task_ids, may_create_task
from services.chatbot_service import ChatbotService
from services.task_service import TaskService


def person(identifier: int, organization_role: str, *, role: str = "user"):
    """Tạo người dùng tối giản cho phép thử không cần DB."""

    return SimpleNamespace(
        id=identifier, role=role, organization_role=organization_role,
        organization_domain="UBND", is_active=True, department_id=10,
        is_kpi_eligible=True, manager_id=None, management_scope_json={},
        work_areas=[],
    )


class ChatbotScopeTest(unittest.TestCase):
    """Đảm bảo truy vấn nhiệm vụ không vượt khỏi vai trò đã được xác nhận."""

    def test_manager_filters_by_creator(self):
        """Cấp quản lý chỉ truy vấn mã nhiệm vụ theo người giao là chính họ."""

        db = Mock()
        db.scalars.return_value.all.return_value = [10, 10, 20]
        self.assertEqual(authorized_task_ids(db, person(2, "UNIT_HEAD")), [10, 20])
        self.assertIn("tasks.creator_id", str(db.scalars.call_args.args[0]))

    def test_specialist_filters_by_assignment(self):
        """Chuyên viên chỉ truy vấn nhiệm vụ được phân công cho bản thân."""

        db = Mock()
        db.scalars.return_value.all.return_value = [7]
        self.assertEqual(authorized_task_ids(db, person(3, "SPECIALIST")), [7])
        self.assertIn("task_assignments.user_id", str(db.scalars.call_args.args[0]))

    def test_admin_cannot_search_or_assign_tasks(self):
        """Quản trị kỹ thuật không được giao hoặc tra nhiệm vụ nghiệp vụ."""

        administrator = person(1, "SYSTEM_ADMIN", role="admin")
        db = Mock()
        self.assertEqual(authorized_task_ids(db, administrator), [])
        self.assertFalse(may_create_task(administrator))
        db.scalars.assert_not_called()

    def test_greeting_does_not_trigger_domain_or_task_form(self):
        """Lời chào có câu trả lời cố định, câu nghiệp vụ không bị nhận nhầm."""

        normalized = ChatbotService._normalize_message("Xin chào!")
        self.assertIsNotNone(ChatbotService._greeting_answer(normalized))
        self.assertIsNone(ChatbotService._greeting_answer(
            ChatbotService._normalize_message("Xin chào, KPI của tôi thế nào?")))
        self.assertTrue(ChatbotService._is_task_creation_request("hay giao nhiem vu cho anh a"))
        self.assertFalse(ChatbotService._is_task_creation_request("ai giao viec cho toi"))

    def test_chat_creation_uses_same_assignment_permission(self):
        """Biểu mẫu không thể giao cho người ngoài phạm vi quản lý."""

        head = person(1, "UNIT_HEAD")
        target = person(2, "SPECIALIST")
        target.manager_id = 9
        db = Mock()
        db.get.return_value = target
        payload = TaskCreate(title="Kiểm tra hồ sơ", work_catalog_item_id=1,
                             assigned_user_ids=[2])
        with self.assertRaises(PermissionError):
            TaskService(db).create_authorized(payload, head)
        with patch("services.task_service.can_assign_task", return_value=True):
            with patch.object(TaskService, "create", return_value="đã tạo"):
                self.assertEqual(TaskService(db).create_authorized(payload, head), "đã tạo")

    def test_scanned_pdf_uses_ocr_and_keeps_page_number(self):
        """PDF không có lớp chữ phải dùng OCR và giữ đúng số trang trích dẫn."""

        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        buffer = BytesIO()
        writer.write(buffer)
        with patch.object(ChatbotKnowledgeService, "_ocr_pdf_pages",
                          return_value={1: "Nội dung trang được nhận dạng."}) as ocr:
            entries = ChatbotKnowledgeService._pdf_entries(
                buffer.getvalue(), "legal:test", "Văn bản kiểm thử", "nguon.pdf"
            )
        ocr.assert_called_once()
        self.assertEqual(entries[0].metadata["page"], 1)
        self.assertIn("Nội dung trang", entries[0].content)


if __name__ == "__main__":
    unittest.main()
