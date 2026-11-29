"""사용자 권한 enum (v2.0: 개인 소유자 중심)."""

import enum


class UserRole(enum.StrEnum):
    """사용자 권한."""

    OWNER = "owner"
