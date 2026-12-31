# syntax=docker/dockerfile:1

ARG PYTHON_VERSION="3.14.7"
ARG NODE_VERSION="22"

FROM ghcr.io/astral-sh/uv:latest AS uv

# ==================== Stage 1: Build Frontend ====================
FROM node:${NODE_VERSION}-bookworm-slim AS frontend-builder

ARG RUN_FRONTEND_CHECKS=true
WORKDIR /src/frontend
COPY frontend/package.json frontend/yarn.lock ./
RUN --mount=type=cache,target=/usr/local/share/.cache/yarn \
    corepack enable \
    && yarn install --frozen-lockfile --ignore-scripts --network-timeout 180000

COPY frontend/ ./
RUN yarn build:icons \
    && if [ "${RUN_FRONTEND_CHECKS}" = "true" ]; then yarn typecheck && yarn test:run --serial; fi \
    && yarn vite build

# ==================== Stage 2: Build Backend Venv ====================
FROM python:${PYTHON_VERSION}-slim-trixie AS backend-venv

ENV LANG="C.UTF-8" \
    TZ="Asia/Shanghai" \
    VENV_PATH="/opt/venv" \
    PYTHONDONTWRITEBYTECODE=1
ENV PATH="${VENV_PATH}/bin:${PATH}"

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY --from=uv /uv /usr/local/bin/uv
COPY backend/pyproject.toml backend/uv.lock backend/version.py ./
RUN --mount=type=cache,target=/root/.cache/uv \
    python3 -m venv --without-pip "${VENV_PATH}" \
    && UV_PROJECT_ENVIRONMENT="${VENV_PATH}" uv sync --locked \
        --no-default-groups \
        --group runtime-standard \
        --no-install-project

# ==================== Stage 3: Final Runtime ====================
FROM python:${PYTHON_VERSION}-slim-trixie AS final

ENV LANG="C.UTF-8" \
    TZ="Asia/Shanghai" \
    CONFIG_DIR="/config" \
    PORT="3001" \
    NGINX_PORT="3000" \
    UMASK="000" \
    VENV_PATH="/opt/venv" \
    PYTHONPATH="/app"
ENV PATH="${VENV_PATH}/bin:${PATH}"

# 安装 nginx、supervisor、tini 以及漫画解包/PDF 渲染工具（unar/p7zip-full/poppler-utils）
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        curl \
        nginx \
        supervisor \
        tini \
        tzdata \
        unar \
        p7zip-full \
        unzip \
        poppler-utils \
        libjemalloc2 \
    && ln -sf "/usr/share/zoneinfo/${TZ}" /etc/localtime \
    && echo "${TZ}" > /etc/timezone \
    && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

COPY --from=backend-venv "${VENV_PATH}" "${VENV_PATH}"
COPY --from=frontend-builder /src/frontend/dist /public
COPY backend/ /app/
COPY docker/nginx.conf /etc/nginx/mangapilot.conf
COPY docker/supervisord.conf /etc/supervisor/mangapilot.conf
COPY docker/entrypoint.sh /entrypoint.sh

RUN chmod +x /entrypoint.sh \
    && site_packages="$(${VENV_PATH}/bin/python3 -c 'import sysconfig; print(sysconfig.get_path("purelib"))')" \
    && echo "/app/" > "${site_packages}/app.pth" \
    && mkdir -p /config /data /run

WORKDIR /app
EXPOSE 3000
VOLUME ["/config", "/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -fsS --connect-timeout 2 --max-time 3 "http://127.0.0.1:${PORT:-3001}/health/ready" >/dev/null || exit 1

ENTRYPOINT ["/usr/bin/tini", "-g", "--", "/entrypoint.sh"]
