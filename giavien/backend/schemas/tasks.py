from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def utc_deadline(value: datetime) -> datetime:
    """Lưu hạn xử lý về UTC không kèm múi giờ, thống nhất với các mốc trong DB."""

    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


Deadline = Annotated[datetime, AfterValidator(utc_deadline)]


class TaskAssignmentIn(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    user_id: int
    progress_percent: float = 0


class TaskCreate(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    title: str
    description: str | None = None
    creator_id: int | None = None
    department_id: int | None = None
    work_catalog_item_id: int | None = None
    deadline: Deadline | None = None
    priority: str = "MEDIUM"
    assigned_user_ids: list[int] = Field(default_factory=list)


class TaskUpdate(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    title: str | None = None
    description: str | None = None
    work_catalog_item_id: int | None = None
    deadline: Deadline | None = None
    priority: str | None = None


class TaskStatusUpdate(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    status: str
    progress_percent: float | None = Field(default=None, ge=0, le=100)


class AssignmentVerification(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    quality_status: str
    major_error_count: int = 0
    late_count: int = 0
    verification_note: str | None = None
    quality_exception_reason: str | None = None
    quality_exception_supporting_record: str | None = None
    delay_exception_reason: str | None = None
    delay_exception_supporting_record: str | None = None


class TaskOut(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    id: int
    title: str
    description: str | None = None
    creator_id: int | None = None
    department_id: int | None = None
    work_catalog_item_id: int | None = None
    work_catalog_code: str | None = None
    deadline: datetime | None = None
    catalog_name: str | None = None
    expected_output: str | None = None
    complexity_group: str | None = None
    catalog_score: float | None = None
    conversion_factor: float | None = None
    assignment_authority: str | None = None
    position_scope: str | None = None
    status: str
    priority: str
    created_at: datetime
    updated_at: datetime
    assignees: list[dict] = Field(default_factory=list)
    evidence_count: int = 0

    model_config = ConfigDict(from_attributes=True)
