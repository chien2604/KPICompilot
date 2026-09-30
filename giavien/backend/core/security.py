"""Tiện ích bảo mật: hash password, verify password, tạo & kiểm tra JWT token."""

from datetime import datetime, timedelta, timezone

import bcrypt
from jose import JWTError, jwt

from core.config import get_settings


def hash_password(plain: str) -> str:
    """Băm dữ liệu nhạy cảm bằng thuật toán đã cấu hình."""

    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    """Xác minh dữ liệu theo quy tắc và quyền hiện tại."""

    try:
        return bcrypt.checkpw(plain.encode(), hashed.encode())
    except Exception:
        return False


def create_access_token(data: dict) -> str:
    """Tạo dữ liệu mới sau khi kiểm tra đầu vào."""

    settings = get_settings()
    payload = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    payload["exp"] = expire
    return jwt.encode(
        payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm
    )


def decode_access_token(token: str) -> dict | None:
    """Giải mã và kiểm tra dữ liệu xác thực."""

    settings = get_settings()
    try:
        return jwt.decode(
            token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm]
        )
    except JWTError:
        return None
