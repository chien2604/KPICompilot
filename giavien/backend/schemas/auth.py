from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    access_token: str
    token_type: str = "bearer"
    user_id: int
    full_name: str
    email: str | None
    role: str
    kpi_role_template: str
    organization_role: str
    position_title: str | None
    department_id: int | None
    department_name: str | None
    avatar_url: str | None
    level: int
    is_admin: bool = False


class ChangePasswordRequest(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    old_password: str
    new_password: str = Field(min_length=8)


class ResetPasswordRequest(BaseModel):
    """Khai báo cấu trúc dữ liệu và quy tắc kiểm tra dùng cho API."""

    email: EmailStr
    old_password: str
    new_password: str = Field(min_length=8)
