#!/usr/bin/env bash
# 운영 API를 중지하지 않는다. systemd EnvironmentFile 또는 명시적 환경 변수만 사용한다.
set -euo pipefail
umask 077
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
exec .venv/bin/python -m scripts.nightly
