"""통합 AI · 경량 검색 제공자 설정 모델.

v1 에서 `llm_setting`, `provider_connection`, `provider_credential` 세 곳에 흩어져 있던
암호화 자격증명과 모델 선택을 단일 테이블로 통합한다.
평문 API 키는 절대 저장하거나 반환하지 않으며, Fernet/MultiFernet 암호문과 마지막 4자 힌트만 둔다.
"""

from __future__ import annotations

import enum

from sqlalchemy import Boolean, Index, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from sooljang.infrastructure.database.base import Base, EntityMixin


class ProviderKind(enum.StrEnum):
    """지원하는 AI 및 경량 웹 검색 제공자."""

    OPENAI = "openai"
    GEMINI = "gemini"
    CLAUDE = "claude"
    CLAUDE_EXTRA = "claude_extra"
    NAVER_HUB = "naver_hub"
    NAVER_LEGACY = "naver_legacy"
    BRAVE = "brave"
    EXA = "exa"


AI_PROVIDER_KINDS = frozenset(
    {
        ProviderKind.OPENAI,
        ProviderKind.GEMINI,
        ProviderKind.CLAUDE,
        ProviderKind.CLAUDE_EXTRA,
    }
)
SEARCH_PROVIDER_KINDS = frozenset(
    {
        ProviderKind.NAVER_HUB,
        ProviderKind.NAVER_LEGACY,
        ProviderKind.BRAVE,
        ProviderKind.EXA,
    }
)

DEFAULT_MODELS: dict[ProviderKind, str] = {
    ProviderKind.OPENAI: "gpt-6-luna",
    ProviderKind.GEMINI: "gemini-4-hydrogen",
    ProviderKind.CLAUDE: "claude-sonnet-5-5",
    ProviderKind.CLAUDE_EXTRA: "claude-sonnet-5-5",
}


class AiProviderSetting(Base, EntityMixin):
    """사용자별 AI / 검색 제공자 설정."""

    __tablename__ = "ai_provider_setting"

    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    encrypted_api_key: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    api_key_hint: Mapped[str | None] = mapped_column(String(8), default=None)
    #: 네이버 API 처럼 키가 2개(client_id + client_secret)인 경우 보조 시크릿을 담는다.
    extra_encrypted_secret: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    extra_secret_hint: Mapped[str | None] = mapped_column(String(8), default=None)
    model: Mapped[str | None] = mapped_column(String(120), default=None)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        Index(
            "uq_ai_provider_setting_user_provider",
            "user_id",
            "provider",
            unique=True,
            postgresql_where="deleted_at IS NULL",
        ),
    )

    def __repr__(self) -> str:
        return f"<AiProviderSetting user={self.user_id} provider={self.provider!r}>"
