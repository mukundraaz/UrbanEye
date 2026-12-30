"""Backend settings loaded from the project-level .env file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    DATABASE_URL: str = "mysql+pymysql://urbaneye:urbaneye_pass@127.0.0.1:3307/urbaneye_db"
    TEST_DATABASE_URL: str | None = None

    SECRET_KEY: str = "dev-only-change-this-secret-key-before-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    UPLOAD_DIR: str = "uploads"
    MAX_FILE_SIZE_MB: int = 500
    MAX_GPX_SIZE_MB: int = 5

    MODEL_PATH: str = "ai_module/models/urbaneye_yolov8.pt"
    CONFIDENCE_THRESHOLD: float = 0.25
    FRAME_INTERVAL: int = 15
    MAX_FRAMES: int = 600
    YOLO_DEVICE: str = "cpu"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    PUBLIC_BACKEND_URL: str = "http://localhost:8000"
    FRONTEND_URL: str = "http://localhost:5173"

    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    @property
    def upload_root(self) -> Path:
        configured = Path(self.UPLOAD_DIR)
        return configured if configured.is_absolute() else (PROJECT_ROOT / configured)

    @property
    def videos_dir(self) -> Path:
        return self.upload_root / "videos"

    @property
    def frames_dir(self) -> Path:
        return self.upload_root / "frames"

    @property
    def gps_dir(self) -> Path:
        return self.upload_root / "gps"

    @property
    def reports_dir(self) -> Path:
        return PROJECT_ROOT / "reports"

    @property
    def model_path_abs(self) -> Path:
        configured = Path(self.MODEL_PATH)
        return configured if configured.is_absolute() else (PROJECT_ROOT / configured).resolve()

    @property
    def max_video_bytes(self) -> int:
        return int(self.MAX_FILE_SIZE_MB * 1024 * 1024)

    @property
    def max_gpx_bytes(self) -> int:
        return int(self.MAX_GPX_SIZE_MB * 1024 * 1024)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
