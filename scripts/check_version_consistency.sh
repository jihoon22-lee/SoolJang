#!/usr/bin/env bash
# Python, 웹 패키지와 두 lockfile의 프로젝트 버전을 대조한다.
# PR에서는 인자 없이 호출하고 릴리스에서는 v 접두어를 제외한 태그를 전달한다.
# Python 3.11+ 표준 라이브러리만 사용한다.
set -euo pipefail

repository_root="$(git rev-parse --show-toplevel)"
cd "$repository_root" || exit 2

expected="${1:-}"

py_version="$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
init_version="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' src/sooljang/__init__.py)"
pkg_version="$(python3 -c 'import json; print(json.load(open("web/package.json"))["version"])')"

uv_version="$(python3 -c 'import tomllib; data = tomllib.load(open("uv.lock", "rb")); [project] = [entry for entry in data["package"] if entry["name"] == "sooljang"]; print(project["version"])')"
npm_version="$(python3 -c 'import json; print(json.load(open("web/package-lock.json"))["version"])')"
npm_root_version="$(python3 -c 'import json; print(json.load(open("web/package-lock.json"))["packages"][""]["version"])')"

failures=0

check() {
    local name="$1" value="$2"
    if [[ "$value" != "$py_version" ]]; then
        echo "  [$name] $value != pyproject.toml 의 $py_version" >&2
        failures=$((failures + 1))
    fi
}

if [[ -z "$init_version" ]]; then
    echo "  [src/sooljang/__init__.py] __version__ 를 찾을 수 없습니다" >&2
    failures=$((failures + 1))
else
    check "src/sooljang/__init__.py" "$init_version"
fi

check "web/package.json" "$pkg_version"
check "uv.lock (sooljang)" "$uv_version"
check "web/package-lock.json" "$npm_version"
check "web/package-lock.json (root)" "$npm_root_version"

if [[ -n "$expected" ]]; then
    if [[ "$py_version" != "$expected" ]]; then
        echo "  [pyproject.toml] $py_version != 태그 $expected" >&2
        failures=$((failures + 1))
    fi
fi

if (( failures > 0 )); then
    echo "버전 불일치: ${failures}건" >&2
    exit 1
fi

echo "버전 일치: $py_version"
