"""시음 기록 삭제 테스트 도우미 (v2.0)."""

import httpx
from fastapi.testclient import TestClient


def remove_tasting_record(client: TestClient, prefix: str, tasting_id: str) -> httpx.Response:
    return client.delete(f"{prefix}/tastings/{tasting_id}")
