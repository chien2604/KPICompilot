from core.deps import get_current_user
from core.organization import UBND_AUTHORITY_ROLE
from core.permissions import (
    can_manage_task,
    can_verify_task_result,
    get_visible_users,
    is_admin,
)
from db.database import get_db
from db.models.evidences import TaskEvidence
from db.models.tasks import Task, TaskAssignment
from db.models.users import User
from fastapi import APIRouter, Depends, HTTPException
from schemas.tasks import (
    AssignmentVerification,
    TaskCreate,
    TaskStatusUpdate,
    TaskUpdate,
)
from services.audit_service import record_audit_event
from services.task_service import (
    TaskService,
    effective_task_status_expression,
    mark_assignment_submitted,
    sync_task_status,
    task_to_dict,
)
from sqlalchemy import extract, func
from sqlalchemy.orm import Session

router = APIRouter(prefix="/tasks", tags=["tasks"])


def apply_task_visibility(query, current_user: User):
    """Giới hạn truy vấn nhiệm vụ theo phạm vi tổ chức của người dùng."""

    if is_admin(current_user) or current_user.organization_role == UBND_AUTHORITY_ROLE:
        return query
    visible_users = get_visible_users(
        current_user,
        query.session.query(User).all(),
    )
    visible_user_ids = [user.id for user in visible_users]
    return query.filter(
        Task.assignments.any(TaskAssignment.user_id.in_(visible_user_ids))
    )


@router.get("")
def list_tasks(
    status: str | None = None,
    department_id: int | None = None,
    assigned_user_id: int | None = None,
    creator_id: int | None = None,
    month: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict]:
    """Liệt kê các bản ghi phù hợp với phạm vi cho phép."""

    query = apply_task_visibility(db.query(Task), current_user)
    if status:
        query = query.filter(effective_task_status_expression() == status)

    if assigned_user_id:
        query = query.filter(
            Task.assignments.any(TaskAssignment.user_id == assigned_user_id)
        )
    if department_id:
        query = query.filter(Task.department_id == department_id)

    if creator_id:
        query = query.filter(Task.creator_id == creator_id)
    if month:
        year, month_value = month.split("-")
        query = query.filter(
            extract("year", Task.created_at) == int(year),
            extract("month", Task.created_at) == int(month_value),
        )
    # Danh sách đã giao ưu tiên lần giao mới nhất; sửa nhiệm vụ không đổi thứ tự.
    ordering = (
        (Task.created_at.desc().nullslast(), Task.id.desc())
        if creator_id is not None
        else (Task.deadline.asc().nullslast(),)
    )
    return [
        task_to_dict(task)
        for task in query.order_by(*ordering).all()
    ]


@router.get("/stats")
def task_stats(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> dict:
    """Thống kê số nhiệm vụ theo trạng thái trong phạm vi được xem."""

    status_expression = effective_task_status_expression().label("effective_status")
    query = apply_task_visibility(
        db.query(status_expression, func.count(func.distinct(Task.id))),
        current_user,
    )

    counts = dict(query.group_by(status_expression).all())
    total = sum(counts.values())
    return {
        "total": total,
        "by_status": counts,
        "completed": counts.get("VERIFIED", 0),
        "overdue": counts.get("OVERDUE", 0),
    }


@router.post("")
def create_task(
    payload: TaskCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Tạo dữ liệu mới sau khi kiểm tra đầu vào."""

    try:
        return task_to_dict(TaskService(db).create_authorized(payload, current_user))
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/{task_id}")
def get_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Trả về một nhiệm vụ nếu người dùng có quyền xem."""

    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhiệm vụ")

    visible_task = apply_task_visibility(db.query(Task), current_user).filter(
        Task.id == task_id
    ).first()
    if visible_task is None:
        raise HTTPException(status_code=403, detail="Bạn không có quyền xem nhiệm vụ này.")

    return task_to_dict(task)


@router.patch("/{task_id}")
def update_task(
    task_id: int,
    payload: TaskUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Cập nhật dữ liệu được chỉ định sau khi kiểm tra đầu vào."""

    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhiệm vụ")

    if not can_manage_task(current_user, task.creator_id):
        raise HTTPException(status_code=403, detail="Chỉ người giao việc được sửa nhiệm vụ.")
    if task.status == "VERIFIED":
        raise HTTPException(
            status_code=409,
            detail="Nhiệm vụ đã xác minh nên không thể chỉnh sửa.",
        )
    try:
        return task_to_dict(TaskService(db).update(task, payload, current_user.id))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Xóa dữ liệu được chỉ định trong phạm vi cho phép."""

    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhiệm vụ")

    if not can_manage_task(current_user, task.creator_id):
        raise HTTPException(status_code=403, detail="Chỉ người giao việc được xóa nhiệm vụ.")
    if task.status == "VERIFIED":
        raise HTTPException(
            status_code=409,
            detail="Nhiệm vụ đã xác minh nên không thể xóa.",
        )

    record_audit_event(
        db,
        actor_id=current_user.id,
        action="TASK_DELETED",
        entity_type="TASK",
        entity_id=task.id,
        before={"title": task.title, "catalog_code": task.catalog_code_snapshot},
    )
    db.delete(task)
    db.commit()
    return {"ok": True}


@router.patch("/{task_id}/status")
def update_status(
    task_id: int,
    payload: TaskStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Cập nhật dữ liệu được chỉ định sau khi kiểm tra đầu vào."""

    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Không tìm thấy nhiệm vụ")

    assignment = next(
        (item for item in task.assignments if item.user_id == current_user.id), None
    )
    if assignment is None:
        raise HTTPException(
            status_code=403, detail="Chỉ người thực hiện được cập nhật tiến độ của mình."
        )
    if task.status == "VERIFIED" or assignment.status == "VERIFIED":
        raise HTTPException(
            status_code=409,
            detail="Nhiệm vụ đã xác minh nên không thể thay đổi trạng thái.",
        )
    allowed_statuses = {"NOT_STARTED", "IN_PROGRESS", "SUBMITTED"}
    if payload.status not in allowed_statuses:
        raise HTTPException(
            status_code=400,
            detail="Trạng thái hợp lệ: NOT_STARTED, IN_PROGRESS hoặc SUBMITTED.",
        )
    if payload.status == "SUBMITTED":
        if not any(item.assignment_id == assignment.id and item.result_type == "PRIMARY_OUTPUT"
                   and item.verification_status in {"PENDING_REVIEW", "VERIFIED"}
                   for item in task.evidences):
            raise HTTPException(status_code=400, detail="Cần nộp ít nhất một sản phẩm đầu ra.")
    before = {"status": assignment.status, "progress_percent": assignment.progress_percent}
    if payload.status == "SUBMITTED":
        mark_assignment_submitted(assignment)
    else:
        assignment.status = payload.status
        assignment.submitted_at = None
        if payload.status == "NOT_STARTED":
            assignment.progress_percent = 0
        elif payload.progress_percent is not None:
            assignment.progress_percent = payload.progress_percent
        sync_task_status(task)
    record_audit_event(
        db,
        actor_id=current_user.id,
        action="ASSIGNMENT_STATUS_UPDATED",
        entity_type="TASK_ASSIGNMENT",
        entity_id=assignment.id,
        before=before,
        after={"status": assignment.status, "progress_percent": assignment.progress_percent},
    )
    db.commit()
    db.refresh(task)
    return task_to_dict(task)


@router.patch("/{task_id}/assignments/{user_id}/verify")
def verify_assignment_result(
    task_id: int,
    user_id: int,
    payload: AssignmentVerification,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Xác minh dữ liệu theo quy tắc và quyền hiện tại."""

    target_user = db.get(User, user_id)
    if target_user is None or not can_verify_task_result(current_user, target_user):
        raise HTTPException(status_code=403, detail="Không có quyền đánh giá sản phẩm này.")
    if payload.quality_status not in {"PASS", "FAIL"}:
        raise HTTPException(status_code=400, detail="Kết quả chất lượng phải là PASS hoặc FAIL.")
    if payload.major_error_count < 0 or payload.late_count < 0:
        raise HTTPException(status_code=400, detail="Số lần vi phạm không được âm.")
    assignment = (
        db.query(TaskAssignment)
        .filter(
            TaskAssignment.task_id == task_id,
            TaskAssignment.user_id == user_id,
        )
        .first()
    )
    if assignment is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phân công nhiệm vụ.")
    if assignment.status != "SUBMITTED":
        raise HTTPException(status_code=400, detail="Sản phẩm chưa ở trạng thái chờ xác minh.")
    has_verified_output = db.query(TaskEvidence.id).filter(
        TaskEvidence.assignment_id == assignment.id,
        TaskEvidence.result_type == "PRIMARY_OUTPUT",
        TaskEvidence.verification_status == "VERIFIED",
    ).first()
    if has_verified_output is None:
        raise HTTPException(status_code=409, detail="Chưa có sản phẩm đầu ra được xác minh.")
    from datetime import datetime

    before = {"status": assignment.status, "quality_status": assignment.quality_status}
    assignment.status = "VERIFIED"
    assignment.quality_status = payload.quality_status
    assignment.major_error_count = payload.major_error_count
    assignment.late_count = payload.late_count
    assignment.result_verified_by = current_user.id
    assignment.result_verified_at = datetime.utcnow()
    assignment.result_verification_note = payload.verification_note
    assignment.objective_quality_exception = False
    assignment.quality_exception_reason = None
    assignment.quality_exception_supporting_record = None
    assignment.quality_exception_verified_by = None
    assignment.quality_exception_verified_at = None
    assignment.objective_delay_exception = False
    assignment.delay_exception_reason = None
    assignment.delay_exception_supporting_record = None
    assignment.delay_exception_verified_by = None
    assignment.delay_exception_verified_at = None
    if payload.quality_exception_reason or payload.quality_exception_supporting_record:
        if not payload.quality_exception_reason or not payload.quality_exception_supporting_record:
            raise HTTPException(status_code=400, detail="Ngoại lệ chất lượng cần đủ lý do và hồ sơ.")
        assignment.objective_quality_exception = True
        assignment.quality_exception_reason = payload.quality_exception_reason
        assignment.quality_exception_supporting_record = payload.quality_exception_supporting_record
        assignment.quality_exception_verified_by = current_user.id
        assignment.quality_exception_verified_at = datetime.utcnow()
    if payload.delay_exception_reason or payload.delay_exception_supporting_record:
        if not payload.delay_exception_reason or not payload.delay_exception_supporting_record:
            raise HTTPException(status_code=400, detail="Ngoại lệ tiến độ cần đủ lý do và hồ sơ.")
        assignment.objective_delay_exception = True
        assignment.delay_exception_reason = payload.delay_exception_reason
        assignment.delay_exception_supporting_record = payload.delay_exception_supporting_record
        assignment.delay_exception_verified_by = current_user.id
        assignment.delay_exception_verified_at = datetime.utcnow()
    sync_task_status(assignment.task)
    record_audit_event(
        db,
        actor_id=current_user.id,
        action="PRODUCT_VERIFIED",
        entity_type="TASK_ASSIGNMENT",
        entity_id=assignment.id,
        before=before,
        after={"status": assignment.status, "quality_status": assignment.quality_status,
               "major_error_count": assignment.major_error_count, "late_count": assignment.late_count},
        reason=payload.verification_note,
    )
    db.commit()
    db.refresh(assignment.task)
    return task_to_dict(assignment.task)
