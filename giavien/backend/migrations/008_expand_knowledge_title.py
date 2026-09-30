"""Giữ nguyên tiêu đề nguồn KPI dài hơn 500 ký tự khi lập knowledge."""

import sys
from pathlib import Path

from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from db.database import engine  # noqa: E402


def upgrade() -> None:
    """Mở rộng tiêu đề knowledge sang TEXT mà không xóa dữ liệu đã có."""

    with engine.begin() as connection:
        connection.execute(text(
            "ALTER TABLE knowledge_chunks ALTER COLUMN title TYPE TEXT"
        ))


if __name__ == "__main__":
    upgrade()
