"""빌드된 PWA와 실제 API·PostgreSQL을 연결하는 선택형 브라우저 회귀 검사."""

import asyncio
import os
import socket
import subprocess
import threading
import time
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import pytest
import uvicorn
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles
from tests.conftest import _reset_schema

from sooljang.api.app import create_app
from sooljang.infrastructure.database.session import reset_database_state
from sooljang.infrastructure.external import open_food_facts

pytestmark = [
    pytest.mark.requires_db,
    pytest.mark.skipif(
        os.getenv("SOOLJANG_RUN_BROWSER_TESTS") != "1",
        reason="격리 DB·Chromium을 사용하는 opt-in 검사",
    ),
    pytest.mark.timeout(210),
]


def test_real_browser_response_loss_cancel_and_offline_reload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = Path(__file__).resolve().parents[2]
    dist = Path(os.environ.get("SOOLJANG_BROWSER_DIST", root / "web/dist"))
    assert (dist / "sw.js").is_file() and (dist / "index.html").is_file()
    db = urlsplit(os.environ["SOOLJANG_DATABASE_URL"])
    assert db.hostname in {"localhost", "127.0.0.1"} and db.path.endswith("_test")
    asyncio.run(_reset_schema())
    reset_database_state()
    app = create_app()
    public = StaticFiles(directory=dist, html=True)

    # 운영 Nginx의 SPA fallback을 구현하되 /api 라우트는 앱에 맡긴다.
    def index() -> FileResponse:
        return FileResponse(dist / "index.html")

    for route in ("cellar", "cellar/{product_id}", "settings", "insights", "tastings"):
        app.add_api_route("/" + route, index, include_in_schema=False)
    app.mount("/", public)
    external = AsyncMock(return_value=None)
    monkeypatch.setattr(open_food_facts, "lookup", external)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", log_level="error", access_log=False)
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(300):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            subprocess.run(
                ["node", "e2e/collection.mjs", base],
                cwd=root / "web",
                timeout=185,
                check=True,
                env={
                    k: os.environ[k]
                    for k in (
                        "PATH",
                        "HOME",
                        "LANG",
                        "SOOLJANG_BROWSER_REPORT_DIR",
                        "PLAYWRIGHT_BROWSERS_PATH",
                    )
                    if k in os.environ
                },
            )
            external.assert_not_awaited()
        finally:
            server.should_exit = True
            thread.join(timeout=15)
            reset_database_state()
