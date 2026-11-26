FROM node:24-bookworm-slim AS web-build
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src ./src
RUN npm run typecheck && npm run build

FROM python:3.12-slim-bookworm AS backend
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TMPDIR=/tmp/repocheck
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 repocheck \
    && useradd -u 10001 -g 10001 -M -s /usr/sbin/nologin repocheck \
    && install -d -m 0700 -o 10001 -g 10001 /tmp/repocheck
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY repocheck ./repocheck

FROM backend AS test
COPY requirements-dev.txt ./
RUN python -m pip install --no-cache-dir -r requirements-dev.txt
COPY tests ./tests
USER 10001:10001
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]

FROM backend AS runtime
COPY --from=web-build /web/dist ./frontend/dist
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).close()"]
CMD ["python", "-m", "uvicorn", "repocheck.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
