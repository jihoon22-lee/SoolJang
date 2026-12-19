"""애플리케이션 설정.

값은 환경 변수 또는 `.env` 로만 주입한다. 시크릿에 기본값을 두지 않는다. 기본값이
있으면 설정을 잊은 채로 배포되어도 동작해 버려서, 잘못된 구성이 조용히 통과한다.
"""

import os
from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AliasChoices, Field, PostgresDsn, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """환경 변수로 주입되는 애플리케이션 설정."""

    model_config = SettingsConfigDict(
        env_prefix="SOOLJANG_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["local", "test", "production"] = "local"
    debug: bool = False
    log_json: bool | None = None

    database_url: PostgresDsn = Field(
        description="SQLAlchemy 접속 URL. 예: postgresql+psycopg://user:pw@host:5432/db",
    )
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_echo: bool = False

    # 사용자가 기록하는 "오늘"의 기준 시간대. 컨테이너 기본값(UTC)을 따르면 한국 시간
    # 00~09시의 개봉·소진 기록이 전날로 저장된다.
    timezone: str = "Asia/Seoul"

    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)

    # DB 에 저장하는 시크릿을 암호화하는 Fernet 마스터 키.
    # MultiFernet 회전을 위해 이전 키 목록(SOOLJANG_PREVIOUS_SECRET_KEYS)을 선택적으로 받는다.
    secret_key: str = Field(min_length=32, repr=False)
    previous_secret_keys: Annotated[tuple[str, ...], NoDecode] = Field(default=(), repr=False)

    # 첨부파일(라벨·시음 사진 등) 저장 루트.
    upload_dir: str = "uploads"
    backup_status_dir: str | None = None

    # 운영 알림(Discord/Slack/Telegram 호환 Webhook URL). 비워 두면 비활성화.
    alert_webhook_url: str = Field(default="", repr=False)

    # 멀티 AI 제공자 환경 변수 키(표준 이름과 SOOLJANG_ 접두 모두 허용).
    openai_api_key: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices("OPENAI_API_KEY", "SOOLJANG_OPENAI_API_KEY"),
    )
    gemini_api_key: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices(
            "GEMINI_API_KEY", "GOOGLE_API_KEY", "SOOLJANG_GEMINI_API_KEY"
        ),
    )
    claude_api_key: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices(
            "CLAUDE_API_KEY", "ANTHROPIC_API_KEY", "SOOLJANG_CLAUDE_API_KEY"
        ),
    )
    claude_extra_api_key: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices("CLAUDE_EXTRA_API_KEY", "SOOLJANG_CLAUDE_EXTRA_API_KEY"),
    )
    exa_api_key: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices("EXA_API_KEY", "SOOLJANG_EXA_API_KEY"),
    )
    brave_api_key: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices("BRAVE_API_KEY", "SOOLJANG_BRAVE_API_KEY"),
    )
    naver_client_id: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices("NAVER_CLIENT_ID", "SOOLJANG_NAVER_CLIENT_ID"),
    )
    naver_client_secret: str = Field(
        default="",
        repr=False,
        validation_alias=AliasChoices("NAVER_CLIENT_SECRET", "SOOLJANG_NAVER_CLIENT_SECRET"),
    )

    # 레거시 호환 설정(Phase 2 정리 전까지 유지).
    price_watch_worker_enabled: bool = False
    push_vapid_private_key: str = Field(default="", repr=False)
    push_vapid_subject: str = ""
    push_allowed_hosts: Annotated[tuple[str, ...], NoDecode] = (
        "fcm.googleapis.com",
        "updates.push.services.mozilla.com",
        "web.push.apple.com",
    )

    # 프론트엔드 개발 서버 origin. 운영에서는 단일 프록시를 쓰므로 비워 둔다.
    cors_origins: Annotated[tuple[str, ...], NoDecode] = ()

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        """오타 난 시간대는 기동할 때 거절한다."""
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError(f"알 수 없는 시간대입니다: {value!r} (예: Asia/Seoul)") from error
        return value

    @field_validator("cors_origins", "push_allowed_hosts", "previous_secret_keys", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """쉼표로 구분한 문자열도 허용한다."""
        if isinstance(value, str):
            return tuple(item.strip() for item in value.split(",") if item.strip())
        return value

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def use_json_logs(self) -> bool:
        return self.is_production if self.log_json is None else self.log_json


@lru_cache
def get_settings() -> Settings:
    """설정을 한 번만 읽어 캐시한다. 테스트는 `get_settings.cache_clear()` 로 초기화한다."""
    env_file = os.environ.get("SOOLJANG_ENV_FILE", ".env")
    return Settings(_env_file=env_file or None)
