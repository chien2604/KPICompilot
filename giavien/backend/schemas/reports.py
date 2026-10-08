from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ReportGenerateIn(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    report_type: str = "WEEKLY"
    period: str
    department_id: int | None = None
    created_by: int | None = None


class ReportContentUpdateIn(BaseModel):
    """Payload sửa báo cáo, chấp nhận Markdown cũ hoặc HTML từ trình soạn thảo."""

    content: str


class ReportOut(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    id: int
    report_type: str
    period: str
    department_id: int | None = None
    content: str
    content_html: str | None = None
    summary_json: dict
    created_by: int | None = None
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
