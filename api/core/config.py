from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings

EXAMPLE_SECRET_KEY = "change-me-in-production"
BASE_DIR = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    API_ROOT: str = "/api"
    PROJECT_NAME: str = "WinConveyoR API"
    DATABASE_URL: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/abstract_api"
    RATE_LIMIT: str = "200/minute"
    SECRET_KEY: str      # signs the tokens: no default, whoever knows it can act on any account
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    STORAGE_DIR: Path = BASE_DIR / "storage" / "packages"
    MAX_ARCHIVE_SIZE: int = 512 * 1024 * 1024       # bytes

    @field_validator("SECRET_KEY")
    @classmethod
    def _refuse_the_example(cls, value: str) -> str:
        if (not value or value == EXAMPLE_SECRET_KEY):
            raise ValueError("set your own, for instance with: openssl rand -hex 32")
        return (value)

    class Config:
        env_file = BASE_DIR / ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False

@lru_cache
def get_settings() -> "Settings":
    return Settings()  # type: ignore[call-arg]  # read from the environment
