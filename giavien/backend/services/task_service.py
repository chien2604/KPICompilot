from collections import Counter
from datetime import datetime
import logging

from db.models.kpi import WorkCatalogItem
from db.models.tasks import Task, TaskAssignment
from db.models.users import User
from core.permissions import can_assign_task, is_admin
from core.organization import SPECIALIST_ROLE
from schemas.tasks import TaskCreate, TaskUpdate
from sqlalchemy import case
from sqlalchemy.orm import Session

from services.audit_service import record_audit_event
from services.work_catalog_service import is_catalog_item_assignable

OPEN_TASK_STATUSES = ("NOT_STARTED", "IN_PROGRESS")
LOGGER = logging.getLogger(__name__)


def sync_task_status(task: Task) -> None:
    """Tổng hợp trạng thái từ tất cả người thực hiện, kể cả phần đã xác minh."""

    statuses = {item.status for item in task.assignments}
    if statuses == {"VERIFIED"}:
        task.status = "VERIFIED"
        task.completed_at = task.completed_at or datetime.utcnow()
    elif statuses and statuses <= {"SUBMITTED", "VERIFIED"}:
        task.status = "SUBMITTED"
        task.completed_at = None
    else:
        task.status = "IN_PROGRESS" if statuses - {"NOT_STARTED"} else "NOT_STARTED"
        task.completed_at = None


def mark_assignment_submitted(assignment: TaskAssignment) -> None:
    """Nộp sản phẩm và cập nhật tiến độ trong cùng giao dịch với minh chứng."""

    if assignment.status == "VERIFIED" or assignment.task.status == "VERIFIED":
        raise ValueError("Phân công đã xác minh nên không thể nộp thêm sản phẩm.")
    assignment.status = "SUBMITTED"
    assignment.progress_percent = 100
    assignment.submitted_at = datetime.utcnow()
    sync_task_status(assignment.task)


def effective_task_status_expression():
    """Tạo biểu thức SQL xác định trạng thái nhiệm vụ có xét hạn chót."""

    return case(
        (
            Task.deadline < datetime.utcnow(),
            case(
                (Task.status.in_(OPEN_TASK_STATUSES), "OVERDUE"),
                else_=Task.status,
            ),
        ),
        else_=Task.status,
    )


def effective_task_status(task: Task) -> str:
    """Tính trạng thái hiện tại của một nhiệm vụ có xét hạn chót."""

    if (
        task.deadline is not None
        and task.deadline < datetime.utcnow()
        and task.status in OPEN_TASK_STATUSES
    ):
        return "OVERDUE"
    return task.status


def task_to_dict(task: Task) -> dict:
    """Chuẩn hóa một nhiệm vụ cho mọi API hiển thị nhiệm vụ."""

    evidence_counts = Counter(item.assignment_id for item in task.evidences)
    verified_counts = Counter(item.assignment_id for item in task.evidences
                              if item.result_type == "PRIMARY_OUTPUT" and item.verification_status == "VERIFIED")
    submitted_counts = Counter(item.assignment_id for item in task.evidences
                               if item.result_type == "PRIMARY_OUTPUT"
                               and item.verification_status in {"PENDING_REVIEW", "VERIFIED"})
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description,
        "creator_id": task.creator_id,
        "department_id": task.department_id,
        "work_catalog_item_id": task.work_catalog_item_id,
        "work_catalog_code": task.catalog_code_snapshot,
        "deadline": task.deadline,
        "catalog_name": task.catalog_name_snapshot,
        "expected_output": task.expected_output_snapshot,
        "complexity_group": task.complexity_group_snapshot,
        "catalog_score": task.catalog_score_snapshot,
        "conversion_factor": task.conversion_factor_snapshot,
        "assignment_authority": task.assignment_authority,
        "position_scope": task.position_scope,
        "status": effective_task_status(task),
        "priority": task.priority,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "completed_at": task.completed_at,
        "assignees": [
            {
                "assignment_id": item.id,
                "user_id": item.user_id,
                "full_name": item.user.full_name if item.user else None,
                "progress_percent": item.progress_percent,
                "status": item.status,
                "submitted_at": item.submitted_at,
                "result_verified_at": item.result_verified_at,
                "result_verification_note": item.result_verification_note,
                "evidence_count": evidence_counts[item.id],
                "submitted_output_count": submitted_counts[item.id],
                "verified_output_count": verified_counts[item.id],
                "self_score": item.self_score,
                "leader_score": item.leader_score,
                "final_score": item.final_score,
                "quality_status": item.quality_status,
                "major_error_count": item.major_error_count,
                "late_count": item.late_count,
            }
            for item in task.assignments
        ],
        "evidence_count": len(task.evidences),
    }


class TaskService:
    """Đóng gói nghiệp vụ của thành phần dịch vụ tương ứng."""

    def __init__(self, db: Session) -> None:
        """Khởi tạo đối tượng và lưu các phụ thuộc cần thiết."""

        self.db = db

    def create_authorized(self, payload: TaskCreate, actor: User) -> Task:
        """Kiểm tra quyền và người nhận trước khi giao việc qua mọi kênh."""

        if is_admin(actor) or actor.organization_role == SPECIALIST_ROLE:
            raise PermissionError("Bạn không có quyền giao nhiệm vụ.")
        if not payload.assigned_user_ids:
            raise ValueError("Cần chọn ít nhất một người thực hiện.")
        if len(set(payload.assigned_user_ids)) != len(payload.assigned_user_ids):
            raise ValueError("Danh sách người thực hiện bị trùng.")
        targets = []
        for user_id in payload.assigned_user_ids:
            target = self.db.get(User, user_id)
            if not target or not can_assign_task(actor, target):
                raise PermissionError(f"Không có quyền giao việc cho người dùng có mã {user_id}.")
            targets.append(target)
        payload = payload.model_copy(update={
            "creator_id": actor.id,
            "department_id": targets[0].department_id
            if len({target.department_id for target in targets}) == 1 else None,
        })
        return self.create(payload, actor.id)

    def create(self, payload: TaskCreate, actor_id: int) -> Task:
        """Tạo bản ghi mới từ dữ liệu đầu vào đã kiểm tra."""

        task_data = payload.model_dump(exclude={"assigned_user_ids"})
        if payload.work_catalog_item_id is not None:
            catalog_item = self.db.get(WorkCatalogItem, payload.work_catalog_item_id)
            if catalog_item is None or not catalog_item.is_active:
                raise ValueError("Mã công việc không tồn tại hoặc đã ngừng áp dụng.")
            task_data.update(
                catalog_code_snapshot=catalog_item.code,
                catalog_name_snapshot=catalog_item.name,
                expected_output_snapshot=catalog_item.output,
                complexity_group_snapshot=catalog_item.complexity_group,
                catalog_score_snapshot=catalog_item.conversion_score,
                conversion_factor_snapshot=catalog_item.conversion_factor,
                weight=catalog_item.conversion_factor,
            )
        else:
            raise ValueError("Nhiệm vụ chính thức phải chọn mã trong danh mục công việc.")
        actor = self.db.get(User, actor_id)
        targets = self._load_and_validate_targets(
            payload.assigned_user_ids,
            catalog_item,
        )
        task_data["assignment_authority"] = (
            actor.organization_role if actor is not None else None
        )
        task_data["position_scope"] = ", ".join(
            sorted({target.primary_position_code for target in targets})
        )[:255]
        task = Task(**task_data)
        self.db.add(task)
        self.db.flush()
        for user_id in payload.assigned_user_ids:
            self.db.add(
                TaskAssignment(task_id=task.id, user_id=user_id, progress_percent=0)
            )
        record_audit_event(
            self.db,
            actor_id=actor_id,
            action="TASK_ASSIGNED",
            entity_type="TASK",
            entity_id=task.id,
            after={
                "assignee_ids": payload.assigned_user_ids,
                "catalog_code": task.catalog_code_snapshot,
            },
        )
        self.db.commit()
        self.db.refresh(task)
        self._sync_chatbot_graph(task)
        return task

    def update(self, task: Task, payload: TaskUpdate, actor_id: int) -> Task:
        """Cập nhật bản ghi và lưu lại các thay đổi cần thiết."""

        before = self._task_snapshot(task)
        data = payload.model_dump(exclude_unset=True)
        if "work_catalog_item_id" in data and data["work_catalog_item_id"] is None:
            raise ValueError("Nhiệm vụ chính thức không được bỏ mã danh mục công việc.")
        for key, value in data.items():
            setattr(task, key, value)
        if task.work_catalog_item_id is not None:
            catalog_item = self.db.get(WorkCatalogItem, task.work_catalog_item_id)
            if catalog_item is None or not catalog_item.is_active:
                raise ValueError("Mã công việc không tồn tại hoặc đã ngừng áp dụng.")
            self._load_and_validate_targets(
                [assignment.user_id for assignment in task.assignments],
                catalog_item,
            )
            task.catalog_code_snapshot = catalog_item.code
            task.catalog_name_snapshot = catalog_item.name
            task.expected_output_snapshot = catalog_item.output
            task.complexity_group_snapshot = catalog_item.complexity_group
            task.catalog_score_snapshot = catalog_item.conversion_score
            task.conversion_factor_snapshot = catalog_item.conversion_factor
            task.weight = catalog_item.conversion_factor
        after = self._task_snapshot(task)
        record_audit_event(
            self.db,
            actor_id=actor_id,
            action="TASK_UPDATED",
            entity_type="TASK",
            entity_id=task.id,
            before=before,
            after=after,
        )
        if before["deadline"] != after["deadline"]:
            record_audit_event(
                self.db,
                actor_id=actor_id,
                action="TASK_DEADLINE_CHANGED",
                entity_type="TASK",
                entity_id=task.id,
                before={"deadline": before["deadline"]},
                after={"deadline": after["deadline"]},
            )
        self.db.commit()
        self.db.refresh(task)
        self._sync_chatbot_graph(task)
        return task

    def _sync_chatbot_graph(self, task: Task) -> None:
        """Cập nhật đồ thị phụ trợ mà không làm hỏng giao việc nếu đồ thị lỗi."""

        try:
            from services.chatbot_knowledge_service import ChatbotKnowledgeService

            ChatbotKnowledgeService(self.db).sync_task_graph(task)
        except Exception:
            LOGGER.exception("Không thể cập nhật đồ thị chatbot cho nhiệm vụ %s", task.id)

    def _load_and_validate_targets(
        self,
        target_ids: list[int],
        catalog_item: WorkCatalogItem,
    ) -> list[User]:
        """Nạp dữ liệu nội bộ từ nguồn tương ứng."""

        targets = self.db.query(User).filter(User.id.in_(target_ids)).all()
        if len(targets) != len(target_ids):
            raise ValueError("Danh sách người nhận có tài khoản không hợp lệ hoặc bị trùng.")
        invalid_targets = [
            target.full_name
            for target in targets
            if not is_catalog_item_assignable(catalog_item, target)
        ]
        if invalid_targets:
            raise ValueError(
                "Mã công việc không phù hợp với vị trí/lĩnh vực của: "
                + ", ".join(sorted(invalid_targets))
            )
        return targets

    @staticmethod
    def _task_snapshot(task: Task) -> dict:
        """Tạo ảnh chụp các trường nhiệm vụ phục vụ nhật ký thay đổi."""

        return {
            "title": task.title,
            "description": task.description,
            "work_catalog_item_id": task.work_catalog_item_id,
            "catalog_code": task.catalog_code_snapshot,
            "assignment_authority": task.assignment_authority,
            "position_scope": task.position_scope,
            "deadline": task.deadline.isoformat() if task.deadline else None,
            "priority": task.priority,
        }
