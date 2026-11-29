#!/usr/bin/env bash
# FastAPI OpenAPI 스키마에서 TypeScript 타입(web/src/api/schema.d.ts)을 생성한다.
set -euo pipefail

repo_root="$(git rev-parse --show-toplevel)"
cd "$repo_root"

tmp_json="$(mktemp --suffix=.json)"
trap 'rm -f "$tmp_json"' EXIT

SOOLJANG_ENVIRONMENT=test \
SOOLJANG_DATABASE_URL="postgresql+psycopg://sooljang@127.0.0.1:54329/sooljang_test" \
SOOLJANG_SECRET_KEY="0123456789abcdef0123456789abcdef" \
uv run python -c '
import json, sys
from sooljang.api.app import create_app
app = create_app()
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(app.openapi(), f, ensure_ascii=False, indent=2)
' "$tmp_json"

npx --prefix web openapi-typescript "$tmp_json" -o web/src/api/schema.d.ts
echo "OpenAPI 타입 생성 완료: web/src/api/schema.d.ts"
