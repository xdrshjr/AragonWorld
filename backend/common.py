"""Shared application settings and presence snapshots."""

import os
import json
import logging
import time
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from redis import Redis
from redis.exceptions import RedisError

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.9.1"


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


def room_capacity(room):
    """唯一容量解析：BAY_ROOMS 中该 room 的容量 > BAY_CAPACITY > 32。"""
    raw = os.getenv("BAY_ROOMS", "").strip()
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        if ":" in item:
            name, cap = item.split(":", 1)
            if name.strip() == room:
                try:
                    return max(1, int(cap))
                except ValueError:
                    break
        elif item == room:
            break
    try:
        return max(1, int(os.getenv("BAY_CAPACITY", "32")))
    except ValueError:
        return 32


def room_list():
    """解析 BAY_ROOMS（room:capacity,...）；为空时退化为单线 [(BAY_ROOM, 容量)]。"""
    raw = os.getenv("BAY_ROOMS", "").strip()
    if not raw:
        room = os.getenv("BAY_ROOM", "breeze")
        return [(room, room_capacity(room))]
    pairs = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        if ":" in item:
            name, _ = item.split(":", 1)
            name = name.strip()
        else:
            name = item
        if name and name not in [p[0] for p in pairs]:
            pairs.append((name, room_capacity(name)))
    if not pairs:
        room = os.getenv("BAY_ROOM", "breeze")
        return [(room, room_capacity(room))]
    return pairs


def primary_room():
    return room_list()[0][0]


def room_path(room):
    """主线路走 /ws/town，其余线路走 /ws/town/<room>。"""
    return "/ws/town" if room == primary_room() else "/ws/town/" + room


def driver_counts(agents):
    """按 driverMode 聚合驱动分布（仅统计被调度器接管的角色）。"""
    counts = {"model": 0, "rules": 0}
    for agent in agents or []:
        mode = agent.get("driverMode")
        if mode == "model":
            counts["model"] += 1
        elif mode:
            counts["rules"] += 1
    return counts


def _text(value):
    """Redis 默认返回 bytes，统一切换为 str（兼容 decode_responses=True 的场景）。"""
    if isinstance(value, (bytes, bytearray)):
        return value.decode()
    return value


class Presence:
    def __init__(self):
        url = os.getenv("REDIS_URL")
        self.redis = (
            Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)
            if url
            else None
        )
        self.room = os.getenv("BAY_ROOM", "breeze")
        self.capacity = room_capacity(self.room)
        self.key = "bay:v2:town:" + self.room
        self.value = None
        self.meta = None
        self._queue = {}  # 进程内降级：character -> [queueId, room, entered_at]
        self._queue_seq = 0
        if self.redis:
            self.redis.ping()

    def publish(self, snapshot):
        self.value = snapshot
        if self.redis:
            self.redis.set(self.key, json.dumps(self.value), ex=6)

    def publish_room(self, meta):
        """写入本线名册元数据（bay:v2:room:<room> EX 6）并登记到 bay:v2:rooms。"""
        self.meta = meta
        if self.redis:
            self.redis.set(
                "bay:v2:room:" + self.room, json.dumps(meta), ex=6
            )
            self.redis.sadd("bay:v2:rooms", self.room)

    def read(self, room=None):
        room = room or self.room
        value = self.value if room == self.room else None
        if self.redis:
            try:
                value = json.loads(
                    self.redis.get("bay:v2:town:" + room) or "null"
                )
            except RedisError:
                logging.exception("Redis presence unavailable")
                value = None
        return value or dict(at=None, residents=[])

    def rooms(self):
        """按 BAY_ROOMS 顺序返回每线在线/容量/状态；配置外残留房间标 unconfigured。"""
        configured = room_list()
        if not self.redis:
            snap = self.value or {}
            online = len(snap.get("residents", []))
            cap = room_capacity(self.room)
            return [
                {
                    "room": self.room,
                    "online": online,
                    "capacity": cap,
                    "status": "open" if online < cap else "full",
                    "wsPath": room_path(self.room),
                    "updated": snap.get("at"),
                    "deepseek": bool(snap.get("deepseek")),
                    "driver": driver_counts(snap.get("agents", [])),
                }
            ]
        result = []
        seen = set()
        try:
            for room, capacity in configured:
                seen.add(room)
                raw = self.redis.get("bay:v2:room:" + room)
                meta = json.loads(raw) if raw else None
                if meta:
                    result.append(meta)
                else:
                    result.append(
                        {
                            "room": room,
                            "online": 0,
                            "capacity": capacity,
                            "status": "offline",
                            "wsPath": room_path(room),
                            "updated": None,
                            "deepseek": False,
                            "driver": {"model": 0, "rules": 0},
                        }
                    )
            members = self.redis.smembers("bay:v2:rooms") or set()
            extra = {_text(room) for room in members} - seen
            for room in sorted(extra):
                raw = self.redis.get("bay:v2:room:" + room)
                meta = json.loads(raw) if raw else None
                if meta:
                    result.append({**meta, "status": "unconfigured"})
        except RedisError:
            logging.exception("Redis rooms unavailable")
            result = [
                {
                    "room": room,
                    "online": 0,
                    "capacity": capacity,
                    "status": "offline",
                    "wsPath": room_path(room),
                    "updated": None,
                    "deepseek": False,
                    "driver": {"model": 0, "rules": 0},
                }
                for room, capacity in configured
            ]
        return result

    def recommend(self, character, kind, preferred=None):
        """选线：优先上次所在线（未满），否则在线/容量比最低且未满的线；全满返回 None。"""
        rooms = [r for r in self.rooms() if r["status"] in ("open", "full")]
        open_rooms = [r for r in rooms if r["status"] == "open"]
        if not open_rooms:
            return None
        if preferred:
            for r in open_rooms:
                if r["room"] == preferred:
                    return preferred
        best = min(
            open_rooms,
            key=lambda r: (
                r["online"] / max(1, r["capacity"]),
                r["online"],
                [x[0] for x in room_list()].index(r["room"])
                if r["room"] in [x[0] for x in room_list()]
                else 999,
            ),
        )
        return best["room"]

    def queue_add(self, character, room):
        """入队并返回 (queueId, position)；已在队中则沿用原 queueId。"""
        if not self.redis:
            if character in self._queue:
                qid, _, _ = self._queue[character]
                return qid, list(self._queue).index(character) + 1
            self._queue_seq += 1
            qid = uuid4().hex[:16]
            self._queue[character] = [qid, room or "", time.time()]
            return qid, list(self._queue).index(character) + 1
        char_key = "bay:v2:queue:" + character
        existing = _text(self.redis.get(char_key))
        if existing:
            qid = existing.split(":", 1)[0]
            rank = self.redis.zrank("bay:v2:queue", character)
            return qid, (int(rank) + 1 if rank is not None else 1)
        qid = uuid4().hex[:16]
        self.redis.zadd("bay:v2:queue", {character: time.time()}, nx=True)
        self.redis.set(char_key, f"{qid}:{room or ''}", ex=120)
        self.redis.set("bay:v2:queue:owner:" + qid, character, ex=120)
        rank = self.redis.zrank("bay:v2:queue", character)
        return qid, (int(rank) + 1 if rank is not None else 1)

    def queue_find(self, queue_id):
        """由 queueId 反查 (character, room)；过期或不存在返回 None。"""
        if not self.redis:
            for character, (qid, room, _) in self._queue.items():
                if qid == queue_id:
                    return character, room
            return None
        owner = _text(self.redis.get("bay:v2:queue:owner:" + queue_id))
        if not owner:
            return None
        raw = _text(self.redis.get("bay:v2:queue:" + owner))
        if not raw:
            return None
        qid, room = (raw.split(":", 1) + [""])[:2]
        if qid != queue_id:
            return None
        return owner, room

    def queue_position(self, character):
        if not self.redis:
            if character not in self._queue:
                return None
            return list(self._queue).index(character) + 1
        rank = self.redis.zrank("bay:v2:queue", character)
        return int(rank) + 1 if rank is not None else None

    def queue_pop(self, character):
        if not self.redis:
            return self._queue.pop(character, None) is not None
        raw = _text(self.redis.get("bay:v2:queue:" + character))
        removed = self.redis.zrem("bay:v2:queue", character)
        if raw:
            qid = raw.split(":", 1)[0]
            self.redis.delete("bay:v2:queue:owner:" + qid)
        self.redis.delete("bay:v2:queue:" + character)
        return bool(removed)

    def queue_size(self):
        if not self.redis:
            return len(self._queue)
        try:
            members = self.redis.zrange("bay:v2:queue", 0, 199)
            stale = []
            for m in members:
                m = m.decode() if isinstance(m, bytes) else m
                if not self.redis.exists("bay:v2:queue:" + m):
                    stale.append(m)
            if stale:
                self.redis.zrem("bay:v2:queue", *stale)
            return int(self.redis.zcard("bay:v2:queue"))
        except RedisError:
            logging.exception("Redis queue unavailable")
            return 0

    def touch_queue(self, character, queue_id):
        if not self.redis:
            return
        char_key = "bay:v2:queue:" + character
        if self.redis.exists(char_key):
            self.redis.expire(char_key, 120)
            self.redis.set(
                "bay:v2:queue:owner:" + queue_id, character, ex=120
            )

    def close(self):
        if self.redis:
            self.redis.close()


def application(name, lifespan):
    server = FastAPI(title=name, version=VERSION, lifespan=lifespan)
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
        started = time.perf_counter()
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        path = request.url.path
        if path.startswith("/api/auth/") or path.startswith("/api/tickets"):
            timing = getattr(request.state, "timing", None) or {}
            parts = [f"app;dur={round((time.perf_counter() - started) * 1000)}"]
            for name in ("session", "authenticate", "issue"):
                if name in timing:
                    parts.append(f"{name};dur={round(timing[name])}")
            response.headers["Server-Timing"] = ", ".join(parts)
        return response

    return server
