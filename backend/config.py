import json
from functools import lru_cache
from typing import Dict, List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from backend/.env."""

    colab_base_url: str = ""
    colab_api_key: str = "change-me-local-colab-secret"
    database_path: str = "./interview_platform.db"
    candidates_file: str = "./candidates.json"
    auth_token_ttl_hours: int = 24
    internal_api_key: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    request_timeout_seconds: float = 120.0

    # Configurable structured interview orchestration
    interview_section_order: str = "coding,hr_behavioral,architecture,written_expression"
    interview_section_counts: str = '{"coding": 1, "hr_behavioral": 1, "architecture": 1, "written_expression": 1}'
    default_difficulty: str = "medium"

    # Isolated code execution sandbox configuration (never run untrusted code in-process)
    # Supported modes: "disabled", "http", "docker"
    code_sandbox_mode: str = "disabled"
    code_sandbox_url: str = ""
    code_sandbox_api_key: str = ""
    code_sandbox_timeout_seconds: float = 5.0
    code_sandbox_memory_mb: int = 128

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def section_order_list(self) -> List[str]:
        valid = {"coding", "hr_behavioral", "architecture", "written_expression"}
        items = [s.strip() for s in self.interview_section_order.split(",") if s.strip() in valid]
        return items or ["coding", "hr_behavioral", "architecture", "written_expression"]

    @property
    def section_counts_dict(self) -> Dict[str, int]:
        defaults = {"coding": 1, "hr_behavioral": 1, "architecture": 1, "written_expression": 1}
        try:
            parsed = json.loads(self.interview_section_counts)
            if isinstance(parsed, dict):
                for k in defaults:
                    if k in parsed and isinstance(parsed[k], int) and 0 <= parsed[k] <= 5:
                        defaults[k] = parsed[k]
        except Exception:
            pass
        return defaults


@lru_cache
def get_settings() -> Settings:
    return Settings()
