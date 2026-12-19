# 프론트엔드(정적 자산) 이미지.
# Tailscale 은 머신당 인증서를 1개만 발급하므로 단일 진입점이 필요하다. 이 컨테이너가
# 정적 자산을 서빙하고 /api 를 백엔드로 넘기는 리버스 프록시 역할을 함께 한다.

FROM node:24.18.0-bookworm-slim AS builder

WORKDIR /app

COPY web/package.json web/package-lock.json ./
RUN npm ci

COPY web/ ./
# web/src/domain/metrics.test.ts 가 Python 쪽과 공유하는 golden-value 픽스처를
# 상대 경로(../../../tests/fixtures)로 참조한다 — 3-way parity 를 위해 한 파일만
# 두는 설계라 이미지에도 같은 상대 위치로 복사해야 한다.
COPY tests/fixtures/ /tests/fixtures/
COPY src/sooljang/domain/search_aliases.json src/sooljang/domain/flavor_groups.json /src/sooljang/domain/
RUN npm run build


FROM nginx:1.29-alpine AS runtime

COPY --from=builder /app/dist /usr/share/nginx/html
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY docker/security-headers.conf /etc/nginx/snippets/security-headers.conf

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget --quiet --tries=1 --spider http://127.0.0.1:8080/ || exit 1
