"""Shared application settings and presence snapshots."""

import os
import json
import logging
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from redis import Redis
from redis.exceptions import RedisError

ROOT = Path(__file__).resolve().parents[1]


def database():
    return (
        os.environ.get("DATABASE_URL")
        or os.environ.get("BAY_DB")
        or Path.home() / ".aragongta" / "bay.sqlite3"
    )


def catalog():
    def read(file):
        return json.loads((ROOT / file).read_text(encoding="utf8"))

    manifest = read("assets/manifest.json")
    return dict(
        map=read("scenes/breeze_bay.json"),
        manifest=manifest,
        styles=read(manifest["styles"]),
    )


def origins():
    return [
        s.strip()
        for s in os.getenv(
            "BAY_ORIGINS",
            "http://127.0.0.1:5173,http://127.0.0.1:5174,http://localhost:5173,http://localhost:5174",
        ).split(",")
        if s.strip()
    ]


def allowed(connection):
    origin = connection.headers.get("origin")
    return (
        not origin
        or origin in origins()
        or origin
        in (
            "http://" + connection.headers["host"],
            "https://" + connection.headers["host"],
        )
    )


class Presence:
    def __init__(self):
        url = os.getenv("REDIS_URL")
        self.redis = (
            Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)
            if url
            else None
        )
        self.key = "bay:v2:town:" + os.getenv("BAY_ROOM", "breeze")
        self.value = None
        if self.redis:
            self.redis.ping()

    def publish(self, snapshot):
        self.value = snapshot
        if self.redis:
            self.redis.set(self.key, json.dumps(self.value), ex=6)

    def read(self):
        value = self.value
        if self.redis:
            try:
                value = json.loads(self.redis.get(self.key) or "null")
            except RedisError:
                logging.exception("Redis presence unavailable")
                value = None
        return value or dict(at=None, residents=[])

    def close(self):
        if self.redis:
            self.redis.close()


def application(name, lifespan):
    server = FastAPI(title=name, version="0.9.1", lifespan=lifespan)
    server.add_middleware(
        CORSMiddleware,
        allow_origins=origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Bay-Client"],
    )

    @server.middleware("http")
    async def check_origin(request: Request, call_next):
        if request.method in ("POST", "PUT", "DELETE") and not allowed(request):
            return JSONResponse({"detail": "来源不允许"}, 403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return server
