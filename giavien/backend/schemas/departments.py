from pydantic import BaseModel, ConfigDict


class DepartmentOut(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    id: int
    name: str
    code: str
    unit_type: str
    parent_id: int | None = None

    model_config = ConfigDict(from_attributes=True)
