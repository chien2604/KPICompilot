"""Giữ nguyên tên tiêu chí KPI cá nhân dài hơn 500 ký tự trong nguồn Word."""

import sys
from pathlib import Path

from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from db.database import engine  # noqa: E402


def upgrade() -> None:
    """Mở rộng cột tên tiêu chí sang TEXT mà không sửa nội dung hay xóa bản ghi."""

    with engine.begin() as connection:
        connection.execute(text(
            "ALTER TABLE kpi_criteria ALTER COLUMN criterion_name TYPE TEXT"
        ))


if __name__ == "__main__":
    upgrade()
