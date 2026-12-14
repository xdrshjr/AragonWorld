# syntax=docker/dockerfile:1

# 单容器一键版：一个镜像里同时有前端产物与 backend.app，进程内不依赖
# PostgreSQL 与 Redis（SQLite + 进程内在线快照），对外只有一个端口。
# 室内 GLB 等大体积素材不打进镜像，由 compose 以只读方式挂到 /app/assets。
FROM node:22-alpine AS web
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY tsconfig.json vite.config.mjs ./
COPY apps ./apps
COPY packages ./packages
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
# HOME 必须指向可写目录：USER 65534 的家目录是 /nonexistent，而
# backend/store.py 在拿到 SQLite 路径时会 mkdir 父目录，BAY_DB 一旦被
# 覆盖成相对路径就会在那里直接崩掉。
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    BAY_DB=/data/bay.sqlite3
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --disable-pip-version-check --retries 5 \
    -r requirements.txt
COPY backend backend
COPY assets/manifest.json assets/
COPY assets/characters/styles.json assets/characters/
COPY scenes/breeze_bay.json scenes/
# 分开写两个目录，避免依赖「源是目录则复制其内容」这条隐式规则。
COPY --from=web /src/dist/game /app/dist/game
COPY --from=web /src/dist/admin /app/dist/admin
# SQLite 落在 /data，属主必须是运行进程，否则首次建表就写不进去。
RUN install -d -o 65534 -g 65534 /data
USER 65534
EXPOSE 8000
CMD ["python","-m","uvicorn","backend.app:app","--host","0.0.0.0","--port","8000","--ws-max-size","4096"]
