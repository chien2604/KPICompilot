from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BASE_DIR.parent


class Settings(BaseSettings):
    """Tập trung cấu hình chạy và các đường dẫn của hệ thống."""

    app_name: str = "AI KPI Copilot - UBND phường Gia Viên"
    api_prefix: str = "/api"
    database_url: str = "postgresql+psycopg://kpi:kpi@localhost:5435/kpi_gia_vien"
    openai_api_key: str | None = None
    openai_model: str = "google/gemini-3.1-flash-lite"
    openai_base_url: str | None = None
    llm_timeout_seconds: float = 18.0
    llm_max_tokens: int = 1600
    groq_api_key: str | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    openrouter_site_url: str = "http://localhost:5192"
    openrouter_app_name: str = "AI KPI Copilot - UBND phường Gia Viên"
    use_real_embeddings: bool = False
    ocr_api_url: str = "http://localhost:9292"
    storage_dir: Path = BASE_DIR / "storage"
    chat_office_engine: str = "auto"
    chat_libreoffice_path: str | None = None
    chat_preview_timeout_seconds: int = 90
    upload_dir: Path = BASE_DIR / "storage" / "uploads"
    kuzu_db_path: Path = BASE_DIR / "storage" / "kuzu_db"
    import_dir: Path = BASE_DIR / "storage" / "imports"
    personnel_import_path: Path = PROJECT_DIR / "chuẩn DS chấm công P.GV.xlsx"
    work_catalog_import_path: Path = PROJECT_DIR / "DM công việc gửi kèm QĐ 15.6.xlsx"
    decision_import_path: Path = (
        PROJECT_DIR / "qd_ban_hanh_tieu_chi_335_2026020260615104129128_Signed.pdf"
    )
    individual_kpi_import_path: Path = (
        PROJECT_DIR / "Bản đánh giá cá nhân -  Đ.c Tùng Trp KT.docx"
    )
    organization_name: str = "Ủy ban nhân dân phường Gia Viên"
    organization_code: str = "UBND_PHUONG_GIA_VIEN"
    bootstrap_admin_name: str | None = None
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None
    smoke_test_base_url: str = "http://localhost:8018"
    smoke_test_email: str | None = None
    smoke_test_password: str | None = None
    cors_origins: str = "http://localhost:5192,http://127.0.0.1:5192"
    jwt_secret_key: str = "change-me-in-production-super-secret-key-kpi-copilot"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 ngày

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    """Nạp cấu hình có bộ nhớ đệm và bảo đảm các thư mục có thể ghi."""

    settings = Settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.kuzu_db_path.mkdir(parents=True, exist_ok=True)
    settings.import_dir.mkdir(parents=True, exist_ok=True)
    return settings
