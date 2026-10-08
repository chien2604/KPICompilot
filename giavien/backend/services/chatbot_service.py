import json
import logging
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from time import perf_counter

from ai_layer.llm_client import get_llm_client
from core.organization import (
    LEADERSHIP_ROLE,
    UNIT_DEPUTY_ROLE,
    UNIT_HEAD_ROLE,
)
from core.permissions import is_admin
from db.models.chat import ChatLog, Conversation
from db.models.evidences import TaskEvidence
from db.models.departments import Department
from db.models.kpi import KPIScore
from db.models.tasks import Task
from db.models.users import User
from repositories.conversation_repository import ConversationRepository
from services.chatbot_knowledge_service import ChatbotKnowledgeService, authorized_task_ids, may_create_task
from services.task_service import effective_task_status
from sqlalchemy import func
from sqlalchemy.orm import Session

PROMPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "ai_layer"
    / "prompts"
    / "chatbot_copilot_prompt.txt"
)
LOGGER = logging.getLogger(__name__)


class ChatbotService:
    """Đóng gói nghiệp vụ của thành phần dịch vụ tương ứng."""

    def __init__(self, db: Session) -> None:
        """Khởi tạo đối tượng và lưu các phụ thuộc cần thiết."""

        self.db = db
        self.llm = get_llm_client()
        self.repo = ConversationRepository(db)

    def create_conversation(self, user_id: int | None = None) -> dict:
        """Tạo dữ liệu mới sau khi kiểm tra đầu vào."""

        return self._conversation_to_dict(self.repo.create(user_id=user_id))

    def list_conversations(self, user_id: int | None = None) -> list[dict]:
        """Liệt kê các bản ghi phù hợp với phạm vi cho phép."""

        return [
            self._conversation_to_dict(item) for item in self.repo.list_active(user_id)
        ]

    def get_conversation(
        self, conversation_id: int, user_id: int | None = None
    ) -> dict | None:
        """Lấy hội thoại đang hoạt động cùng tin nhắn và bản tóm tắt."""

        conversation = self.repo.get_active(conversation_id, user_id)
        if not conversation:
            return None
        summary = self.repo.get_summary(conversation.conversation_id)
        return {
            "conversation": self._conversation_to_dict(conversation),
            "messages": [
                self._message_to_dict(item)
                for item in self.repo.list_messages(conversation.conversation_id)
            ],
            "summary": summary.summary if summary else "",
        }

    def delete_conversation(
        self, conversation_id: int, user_id: int | None = None
    ) -> bool:
        """Xóa dữ liệu được chỉ định trong phạm vi cho phép."""

        conversation = self.repo.get_active(conversation_id, user_id)
        if not conversation:
            return False
        self.repo.soft_delete(conversation)
        return True

    def answer(
        self,
        user: User,
        message: str,
        month: str | None,
        department_id: int | None,
        conversation_id: int | None = None,
    ) -> dict:
        """Tạo câu trả lời theo dữ liệu và phạm vi quyền hiện tại."""

        request_started = perf_counter()
        timings = {
            "scope_ms": 0.0,
            "conversation_ms": 0.0,
            "structured_db_ms": 0.0,
            "rag_ms": 0.0,
            "prompt_ms": 0.0,
            "save_user_ms": 0.0,
            "llm_ms": 0.0,
            "persist_ms": 0.0,
        }
        stage_started = perf_counter()
        access_scope = self._access_scope(user)
        has_organization_scope = access_scope == 0
        effective_dept_id = (
            department_id if has_organization_scope else user.department_id
        )
        timings["scope_ms"] = (perf_counter() - stage_started) * 1000

        stage_started = perf_counter()
        conversation = self._get_or_create_conversation(conversation_id, user.id)
        previous_messages = self.repo.list_messages(
            conversation.conversation_id, limit=12
        )
        previous_user_messages = [m for m in previous_messages if m.role == "user"]
        timings["conversation_ms"] = (perf_counter() - stage_started) * 1000
        normalized = self._normalize_message(message)
        greeting = self._greeting_answer(normalized)
        creating = self._is_task_creation_request(normalized)
        if greeting or creating:
            intent = "GREETING" if greeting else "CREATE_TASK"
            data = {}
            rag_context = {"sources": [], "graph": []}
        else:
            intent = self._fallback_detect_intent(message)
            stage_started = perf_counter()
            data = self._structured_data(
                intent, month, access_scope, user.id, effective_dept_id
            )
            timings["structured_db_ms"] = (perf_counter() - stage_started) * 1000
            stage_started = perf_counter()
            rag_context = ChatbotKnowledgeService(self.db).retrieve(message, user)
            timings["rag_ms"] = (perf_counter() - stage_started) * 1000

        stage_started = perf_counter()
        user_prompt = ""
        if not greeting and not creating:
            user_prompt = self._build_user_prompt(
                user_context=self._build_user_context(user, access_scope),
                history=self._format_history([item for item in previous_messages if item.role == "user"]),
                conversation_summary="",
                message=message,
                structured_data=data,
                rag_context=rag_context,
            )
        sources = rag_context.get("sources", [])[:6]
        timings["prompt_ms"] = (perf_counter() - stage_started) * 1000

        stage_started = perf_counter()
        self.repo.add_message(
            conversation.conversation_id,
            role="user",
            content=message,
            intent=intent,
            metadata_json={
                "month": month,
                "department_id": effective_dept_id,
                "access_scope": access_scope,
            },
        )

        if not previous_user_messages:
            title = "Lời chào" if greeting else self._generate_title(message)
            conversation = self.repo.update_title(conversation, title)
        timings["save_user_ms"] = (perf_counter() - stage_started) * 1000

        stage_started = perf_counter()
        if greeting:
            answer = greeting
        elif creating:
            answer = (
                "Vui lòng điền biểu mẫu giao nhiệm vụ bên dưới. "
                "Nhiệm vụ chỉ được tạo sau khi đồng chí kiểm tra và bấm **Tạo nhiệm vụ**."
                if may_create_task(user) else "Đồng chí không có quyền giao nhiệm vụ qua chatbot."
            )
        else:
            try:
                answer = self.llm.complete(
                    user_prompt, system_prompt=self._load_system_prompt()
                )
            except Exception as error:
                LOGGER.warning(
                    "[Chatbot timing] LLM lỗi, dùng câu trả lời dự phòng: %s",
                    type(error).__name__,
                )
                answer = self._fallback_answer(intent, data)
        timings["llm_ms"] = (perf_counter() - stage_started) * 1000

        stage_started = perf_counter()
        assistant_message = self.repo.add_message(
            conversation.conversation_id,
            role="assistant",
            content=answer,
            intent=intent,
            metadata_json={"structured_data": data, "sources": sources,
                           "action": "CREATE_TASK_FORM" if creating and may_create_task(user) else None},
        )

        self.db.add(
            ChatLog(
                user_id=user.id,
                question=message,
                intent=intent,
                answer=answer,
                sources_json=sources,
            )
        )
        self.db.commit()
        timings["persist_ms"] = (perf_counter() - stage_started) * 1000
        LOGGER.info(
            "[Chatbot timing] total_ms=%.1f scope_ms=%.1f conversation_ms=%.1f "
            "structured_db_ms=%.1f rag_ms=%.1f prompt_ms=%.1f save_user_ms=%.1f "
            "llm_ms=%.1f persist_ms=%.1f intent=%s sources=%d prompt_chars=%d",
            (perf_counter() - request_started) * 1000,
            timings["scope_ms"],
            timings["conversation_ms"],
            timings["structured_db_ms"],
            timings["rag_ms"],
            timings["prompt_ms"],
            timings["save_user_ms"],
            timings["llm_ms"],
            timings["persist_ms"],
            intent,
            len(sources),
            len(user_prompt),
        )

        return {
            "answer": answer,
            "intent": intent,
            "data": data,
            "sources": sources,
            "action": "CREATE_TASK_FORM" if creating and may_create_task(user) else None,
            "conversation_id": conversation.conversation_id,
            "conversation": self._conversation_to_dict(conversation),
            "message": self._message_to_dict(assistant_message),
        }

    @staticmethod
    def _normalize_message(message: str) -> str:
        """Bỏ dấu và chuẩn hóa khoảng trắng để so khớp câu ngắn nhanh."""

        value = unicodedata.normalize("NFD", message.lower().replace("đ", "d"))
        value = "".join(char for char in value if unicodedata.category(char) != "Mn")
        return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", value)).strip()

    @staticmethod
    def _greeting_answer(normalized: str) -> str | None:
        """Trả lời xã giao cố định mà không gọi mô hình hoặc truy xuất tri thức."""

        greetings = {"chao", "xin chao", "hello", "hi", "chao ban", "chao copilot",
                     "chao buoi sang", "chao buoi chieu", "chao buoi toi",
                     "cam on", "cam on ban", "thank you", "thanks", "tam biet", "bye",
                     "ban khoe khong", "khoe khong"}
        if normalized not in greetings:
            return None
        if normalized.startswith(("cam on", "thank")):
            return "Rất vui được hỗ trợ đồng chí. Nếu cần, đồng chí cứ tiếp tục đặt câu hỏi."
        if normalized in {"tam biet", "bye"}:
            return "Chào đồng chí, hẹn gặp lại!"
        if normalized in {"ban khoe khong", "khoe khong"}:
            return "Cảm ơn đồng chí, tôi sẵn sàng hỗ trợ! Đồng chí cần tra cứu nội dung gì?"
        return "Xin chào đồng chí! Tôi có thể hỗ trợ tra cứu tiêu chí KPI và công việc trong phạm vi được phép."

    @staticmethod
    def _is_task_creation_request(normalized: str) -> bool:
        """Nhận biết yêu cầu giao việc trực tiếp để mở biểu mẫu xác nhận."""

        if any(phrase in normalized for phrase in ("da giao", "ai giao", "co quyen giao", "the nao de giao")):
            return False
        return bool(re.match(
            r"^(?:(?:ban |chatbot )?(?:hay |co the |giup toi |toi muon |toi |can |vui long ))?"
            r"(?:giao viec|giao nhiem vu|tao nhiem vu|phan cong viec)(?:\b|$)",
            normalized,
        )) and "khong" not in normalized

    # ── Nhận diện ý định ─────────────────────────────────────────────────────

    def _fallback_detect_intent(self, message: str) -> str:
        """Định tuyến ý định nghiệp vụ bằng quy tắc nhanh trước khi truy xuất."""

        lower = message.lower()

        # KPI cá nhân
        if any(
            k in lower
            for k in [
                "kpi của tôi",
                "điểm của tôi",
                "tôi đạt",
                "kpi bản thân",
                "kết quả kpi",
            ]
        ):
            return "MY_KPI"

        # Nguy cơ / rủi ro KPI
        if any(
            k in lower
            for k in ["nguy cơ", "không đạt", "rủi ro", "kpi thấp", "ai thấp"]
        ):
            return "KPI_RISK_USERS"

        # Tổng kết đơn vị.
        if any(
            k in lower
            for k in [
                "tổng kết đơn vị",
                "tình hình đơn vị",
                "tổng quan đơn vị",
                "đơn vị tôi",
                "tổng kết phòng",
            ]
        ):
            return "DEPT_SUMMARY"

        # Đơn vị chậm tiến độ.
        if any(unit in lower for unit in ["phòng", "đơn vị"]) and any(
            k in lower for k in ["chậm", "quá hạn", "trễ", "chậm tiến độ"]
        ):
            return "SLOW_DEPARTMENTS"

        # Hồ sơ cá nhân / giải thích điểm
        if any(
            k in lower
            for k in ["vì sao", "tại sao", "điểm thấp", "giải thích", "lý do"]
        ):
            return "EMPLOYEE_PROFILE"

        # Minh chứng — kiểm tra TRƯỚC nhiệm vụ để tránh xung đột
        if "minh chứng" in lower:
            return "EVIDENCE_EXPLAIN"

        # Nhiệm vụ / tiến độ
        if any(k in lower for k in ["nhiệm vụ", "tiến độ", "công việc", "task"]):
            return "TASK_STATUS"

        # Báo cáo
        if "báo cáo" in lower:
            return "GENERATE_REPORT"

        return "GENERAL_HELP"

    # ── Dữ liệu có cấu trúc theo phạm vi quyền ───────────────────────────────

    def _structured_data(
        self,
        intent: str,
        month: str | None,
        access_scope: int,
        user_id: int,
        department_id: int | None,
    ) -> dict:
        """Truy vấn dữ liệu có cấu trúc phù hợp ý định và phạm vi người dùng."""

        period = month or datetime.now().strftime("%Y-%m")

        if intent == "MY_KPI":
            return self._query_my_kpi(user_id, period)

        if intent == "KPI_RISK_USERS":
            return self._query_kpi_risk(access_scope, user_id, department_id, period)

        if intent == "SLOW_DEPARTMENTS":
            return self._query_slow_departments(access_scope, user_id, department_id)

        if intent == "DEPT_SUMMARY":
            return self._query_dept_summary(access_scope, user_id, department_id, period)

        if intent == "EMPLOYEE_PROFILE":
            return self._query_employee_profile(
                access_scope, user_id, department_id, period
            )

        if intent in {"TASK_STATUS", "EVIDENCE_EXPLAIN"}:
            return self._query_task_status(access_scope, user_id, department_id)

        # Add organization totals for general questions.
        user_count_query = self.db.query(func.count(User.id)).filter(
            User.role != "admin"
        )
        department_query = self.db.query(Department.name).filter(
            Department.unit_type.in_(["LEADERSHIP", "UNIT"])
        )
        if access_scope == 1 and department_id:
            user_count_query = user_count_query.filter(
                User.department_id == department_id
            )
            department_query = department_query.filter(Department.id == department_id)
        elif access_scope == 2:
            user_count_query = user_count_query.filter(User.id == user_id)
            department_query = department_query.filter(Department.id == department_id)
        users_count = user_count_query.scalar()
        dept_names = [department_name for (department_name,) in department_query.all()]

        data_res = self._query_task_status(access_scope, user_id, department_id)
        data_res["total_employees"] = users_count
        data_res["total_departments"] = len(dept_names)
        data_res["department_list"] = dept_names
        return data_res

    def _query_my_kpi(self, user_id: int, period: str) -> dict:
        """KPI cá nhân: điểm, phân loại, breakdown chi tiết."""
        score = (
            self.db.query(KPIScore)
            .filter(KPIScore.user_id == user_id, KPIScore.period_month == period)
            .first()
        )
        if not score:
            return {
                "period": period,
                "my_kpi": None,
                "message": "Chưa có dữ liệu KPI cho kỳ này",
            }
        return {
            "period": period,
            "my_kpi": {
                "total_score": score.total_score,
                "classification": score.classification,
                "risk_level": score.risk_level,
                "breakdown": score.breakdown_json,
                "ai_explanation": score.ai_explanation,
            },
        }

    def _query_kpi_risk(
        self, access_scope: int, user_id: int, dept_id: int | None, period: str
    ) -> dict:
        """Truy vấn dữ liệu nội bộ theo điều kiện."""
        q = (
            self.db.query(
                User.full_name,
                Department.name,
                KPIScore.total_score,
                KPIScore.risk_level,
            )
            .join(KPIScore, KPIScore.user_id == User.id)
            .outerjoin(Department, Department.id == User.department_id)
            .filter(
                KPIScore.period_month == period,
                KPIScore.risk_level.in_(["HIGH", "MEDIUM"]),
            )
        )
        if access_scope == 1 and dept_id:
            q = q.filter(User.department_id == dept_id)
        elif access_scope == 2:
            q = q.filter(User.id == user_id)

        rows = q.order_by(KPIScore.total_score.asc()).limit(10).all()
        return {
            "period": period,
            "risk_users": [
                dict(name=r[0], department=r[1], score=r[2], risk=r[3]) for r in rows
            ],
        }

    def _query_slow_departments(
        self, access_scope: int, user_id: int, dept_id: int | None
    ) -> dict:
        """Truy vấn dữ liệu nội bộ theo điều kiện."""
        task_ids = authorized_task_ids(self.db, self.db.get(User, user_id))
        q = (
            self.db.query(Department.name, func.count(Task.id))
            .join(Task, Task.department_id == Department.id)
            .filter(Task.id.in_(task_ids), Task.deadline < datetime.utcnow(),
                    Task.status.in_(["NOT_STARTED", "IN_PROGRESS"]))
            .group_by(Department.name)
        )
        if access_scope == 1 and dept_id:
            q = q.filter(Department.id == dept_id)
        rows = q.order_by(func.count(Task.id).desc()).all()
        return {
            "slow_departments": [
                {"department": r[0], "overdue_tasks": r[1]} for r in rows
            ]
        }

    def _query_dept_summary(
        self, access_scope: int, user_id: int, dept_id: int | None, period: str
    ) -> dict:
        """Truy vấn dữ liệu nội bộ theo điều kiện."""
        task_ids = authorized_task_ids(self.db, self.db.get(User, user_id))
        dept_filter = [Task.id.in_(task_ids)]
        if access_scope == 1 and dept_id:
            dept_filter.append(Task.department_id == dept_id)

        task_rows = (
            self.db.query(Task.status, func.count(Task.id))
            .filter(*dept_filter)
            .group_by(Task.status)
            .all()
        )
        task_summary = {status: count for status, count in task_rows}

        return {
            "period": period,
            "dept_summary": {
                "task_by_status": task_summary,
                "scope": "chỉ các nhiệm vụ được phép xem",
            },
        }

    def _query_employee_profile(
        self, access_scope: int, user_id: int, dept_id: int | None, period: str
    ) -> dict:
        """Hồ sơ nhân viên — Lãnh đạo xem nhân viên mình quản; Chuyên viên chỉ xem bản thân."""
        if access_scope == 2:
            # Thành viên chỉ xem bản thân.
            rows = (
                self.db.query(
                    User.full_name,
                    KPIScore.total_score,
                    KPIScore.classification,
                    KPIScore.risk_level,
                    KPIScore.ai_explanation,
                )
                .join(KPIScore, KPIScore.user_id == User.id)
                .filter(KPIScore.period_month == period, User.id == user_id)
                .all()
            )
        else:
            q = (
                self.db.query(
                    User.full_name,
                    KPIScore.total_score,
                    KPIScore.classification,
                    KPIScore.risk_level,
                    KPIScore.ai_explanation,
                )
                .join(KPIScore, KPIScore.user_id == User.id)
                .filter(KPIScore.period_month == period)
            )
            if access_scope == 1 and dept_id:
                q = q.filter(User.department_id == dept_id)
            rows = q.order_by(KPIScore.total_score.asc()).limit(10).all()

        return {
            "period": period,
            "employee_profiles": [
                {
                    "name": r[0],
                    "score": r[1],
                    "classification": r[2],
                    "risk": r[3],
                    "ai_note": r[4] if access_scope == 2 else None,
                }
                for r in rows
            ],
        }

    def _query_task_status(
        self, access_scope: int, user_id: int, dept_id: int | None
    ) -> dict:
        """Truy vấn dữ liệu nội bộ theo điều kiện."""
        task_ids = authorized_task_ids(self.db, self.db.get(User, user_id))
        tasks = self.db.query(Task).filter(Task.id.in_(task_ids)).order_by(
            Task.created_at.desc()).limit(30).all()
        counts: dict[str, int] = {}
        for task in self.db.query(Task).filter(Task.id.in_(task_ids)):
            status = effective_task_status(task)
            counts[status] = counts.get(status, 0) + 1
        evidence_rows = self.db.query(TaskEvidence).filter(
            TaskEvidence.task_id.in_([task.id for task in tasks])
        ).all()
        evidence_by_task: dict[int, list[dict]] = {}
        for evidence in evidence_rows:
            evidence_by_task.setdefault(evidence.task_id, []).append({
                "file_name": evidence.file_name,
                "source_type": evidence.source_type,
                "source_system": evidence.source_system,
                "document_number": evidence.document_number,
                "verification_status": evidence.verification_status,
                "summary": evidence.ai_summary,
                "source_uri": evidence.file_path if evidence.source_type == "EXTERNAL_LINK" else None,
                "extracted_text": (evidence.extracted_text or "")[:1000],
            })
        return {
            "scope": "tasks_created_by_me" if access_scope < 2 else "tasks_assigned_to_me",
            "task_status": counts,
            "tasks": [{
                "id": task.id, "title": task.title, "description": task.description,
                "status": effective_task_status(task),
                "deadline": task.deadline.isoformat() if task.deadline else None,
                "created_at": task.created_at.isoformat() if task.created_at else None,
                "evidences": evidence_by_task.get(task.id, []),
            } for task in tasks],
        }

    # ── Tạo câu lệnh cho mô hình ─────────────────────────────────────────────

    def _access_scope(self, user: User) -> int:
        """Quy đổi vai trò tổ chức thành cấp phạm vi truy cập dữ liệu."""

        if is_admin(user) or user.organization_role == LEADERSHIP_ROLE:
            return 0
        if user.organization_role in {UNIT_HEAD_ROLE, UNIT_DEPUTY_ROLE}:
            return 1
        return 2

    def _build_user_context(self, user: User, access_scope: int) -> str:
        """Xây dựng cấu trúc nội bộ từ dữ liệu đầu vào."""

        dept_name = user.department.name if user.department else "Không xác định"
        role_label = {
            LEADERSHIP_ROLE: "Lãnh đạo UBND phường",
            UNIT_HEAD_ROLE: "Trưởng đơn vị",
            UNIT_DEPUTY_ROLE: "Phó trưởng đơn vị",
            "SPECIALIST": "Công chức chuyên môn, nghiệp vụ",
            "OUT_OF_SCOPE": "Viên chức chưa thuộc phạm vi KPI",
        }.get(user.organization_role, "Cán bộ")
        scope_label = {
            0: "KPI theo vai trò; nhiệm vụ chỉ do chính mình giao",
            1: f"KPI của đơn vị {dept_name}; nhiệm vụ chỉ do chính mình giao",
            2: "KPI cá nhân; nhiệm vụ chỉ được giao cho bản thân",
        }[access_scope]
        return (
            f"Người dùng: {user.full_name}\n"
            f"Chức danh: {user.position_title or role_label}\n"
            f"Vai trò tổ chức: {role_label}\n"
            f"Đơn vị: {dept_name}\n"
            f"Phạm vi truy cập dữ liệu: {scope_label}"
        )

    def _get_or_create_conversation(
        self, conversation_id: int | None, user_id: int | None
    ) -> Conversation:
        """Lấy hội thoại được yêu cầu hoặc tạo hội thoại mới cho người dùng."""

        if conversation_id:
            conversation = self.repo.get_active(conversation_id, user_id)
            if conversation:
                return conversation
        return self.repo.create(user_id=user_id)

    def _load_system_prompt(self) -> str:
        """Đọc câu lệnh hệ thống của Copilot từ tệp cấu hình."""

        return PROMPT_PATH.read_text(encoding="utf-8")

    def _build_user_prompt(
        self,
        user_context: str,
        history: str,
        conversation_summary: str,
        message: str,
        structured_data: dict,
        rag_context: dict,
    ) -> str:
        """Xây dựng cấu trúc nội bộ từ dữ liệu đầu vào."""

        return (
            "THÔNG TIN NGƯỜI DÙNG\n\n"
            f"{user_context}\n\n"
            "---\n\n"
            "LỊCH SỬ HỘI THOẠI\n\n"
            f"{history or '(chưa có lịch sử)'}\n\n"
            "---\n\n"
            "TÓM TẮT HỘI THOẠI\n\n"
            f"{conversation_summary or '(chưa có tóm tắt)'}\n\n"
            "---\n\n"
            "CÂU HỎI HIỆN TẠI\n\n"
            f"{message}\n\n"
            "---\n\n"
            "DỮ LIỆU HỆ THỐNG\n\n"
            f"{json.dumps(structured_data, ensure_ascii=False, indent=2)}\n\n"
            "---\n\n"
            "TRI THỨC TÌM KIẾM LAI VÀ QUAN HỆ ĐỒ THỊ\n\n"
            f"{json.dumps(rag_context, ensure_ascii=False, indent=2)}\n\n"
            "---\n\n"
            "Yêu cầu:\n"
            "- Luôn ưu tiên dữ liệu hệ thống.\n"
            "- Trả lời phù hợp với cấp bậc và phạm vi quản lý của người dùng.\n"
            "- Không bịa số liệu.\n"
            "- Cấp quản lý chỉ được xem nhiệm vụ họ giao; chuyên viên chỉ xem nhiệm vụ được giao cho mình.\n"
            "- Khi nguồn có mã, tên hoặc trang, hãy dẫn rõ trong câu trả lời.\n"
            "- Không bỏ qua ngữ cảnh hội thoại trước đó.\n"
        )

    def _format_history(self, messages: list) -> str:
        """Định dạng dữ liệu nội bộ cho bước xử lý tiếp theo."""

        rows = []
        for item in messages:
            label = {"user": "Người dùng", "assistant": "Trợ lý", "system": "Hệ thống"}.get(
                item.role, item.role
            )
            rows.append(f"{label}: {item.content}")
        return "\n\n".join(rows)

    def _generate_title(self, first_message: str) -> str:
        """Lấy tối đa tám từ đầu làm tiêu đề mà không gọi thêm mô hình."""

        title = first_message.replace('"', "").replace("'", "").strip()
        words = title.split()
        return " ".join(words[:8]) or "Hội thoại KPI"

    def _summarize_if_needed(self, conversation_id: int) -> None:
        """Tóm tắt hội thoại theo chu kỳ để giới hạn ngữ cảnh gửi tới AI."""

        count = self.repo.count_messages(conversation_id)
        if count < 20 or count % 20 != 0:
            return
        messages = self.repo.list_messages(conversation_id, limit=20)
        current_summary = self.repo.get_summary(conversation_id)
        prompt = (
            "Tóm tắt hội thoại dưới đây để dùng làm bộ nhớ cho AI Copilot.\n"
            "Yêu cầu: ngắn gọn, tiếng Việt, giữ lại chủ đề chính, cá nhân/đơn vị được nhắc và câu hỏi đang theo đuổi.\n\n"
            f"Tóm tắt hiện tại:\n{current_summary.summary if current_summary else '(chưa có)'}\n\n"
            f"Tin nhắn gần đây:\n{self._format_history(messages)}"
        )
        try:
            summary = self.llm.complete(prompt)
        except Exception:
            summary = self._format_history(messages)[-1800:]
        self.repo.upsert_summary(conversation_id, summary.strip())

    # ── Fallback answers ──────────────────────────────────────────────────────

    def _fallback_answer(self, intent: str, data: dict) -> str:
        """Tạo kết quả dự phòng khi dịch vụ chính không khả dụng."""

        if intent == "MY_KPI":
            kpi = data.get("my_kpi")
            if not kpi:
                return "Chưa có dữ liệu KPI của bạn cho kỳ này."
            return f"Điểm theo dõi tháng của bạn: {kpi['total_score']} điểm — Mức tham chiếu: {kpi['classification']} — Rủi ro vận hành: {kpi['risk_level']}."
        if intent == "KPI_RISK_USERS":
            names = [item["name"] for item in data.get("risk_users", [])[:5]]
            return "Nhóm có nguy cơ không đạt KPI: " + (
                ", ".join(names) if names else "chưa có dữ liệu rủi ro."
            )
        if intent == "SLOW_DEPARTMENTS":
            rows = data.get("slow_departments", [])
            if not rows:
                return "Chưa ghi nhận đơn vị chậm tiến độ trong dữ liệu hiện có."
            return "Đơn vị chậm tiến độ: " + ", ".join(
                f"{r['department']} ({r['overdue_tasks']} nhiệm vụ quá hạn)"
                for r in rows[:5]
            )
        return "Đã lấy được dữ liệu nghiệp vụ, nhưng LLM chưa phản hồi. Vui lòng kiểm tra cấu hình LLM, quota hoặc kết nối mạng."

    # ── Chuyển đổi dữ liệu trả về ────────────────────────────────────────────

    def _conversation_to_dict(self, conversation: Conversation) -> dict:
        """Chuyển bản ghi hội thoại thành dữ liệu từ điển cho API."""

        return {
            "conversation_id": conversation.conversation_id,
            "user_id": conversation.user_id,
            "title": conversation.title,
            "created_at": conversation.created_at,
            "updated_at": conversation.updated_at,
            "is_deleted": conversation.is_deleted,
        }

    def _message_to_dict(self, message) -> dict:
        """Chuyển bản ghi tin nhắn thành dữ liệu từ điển cho API."""

        return {
            "message_id": message.message_id,
            "conversation_id": message.conversation_id,
            "role": message.role,
            "content": message.content,
            "intent": message.intent,
            "metadata_json": message.metadata_json or {},
            "created_at": message.created_at,
        }
