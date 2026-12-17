"""Account and operations routes. No simulation is run by the separate API service."""

from contextlib import asynccontextmanager
from fastapi import APIRouter, Request, Response, HTTPException, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import logging
import os
import secrets
import json
import time

from .models import (
    NAME_MAX,
    Registration,
    Profile,
    TicketRequest,
    QueueRequest,
    StatusChange,
    Credentials,
    ReportDecision,
)
from .store import ProfileStore, lifetime
from .ledger import overview
from . import agency_store as agency, npcs
from typing import Literal
from .common import (
    Presence,
    application,
    catalog,
    database,
    driver_counts,
    room_list,
    room_path,
    VERSION,
)

router = APIRouter(prefix="/api")


def configure_auth_log():
    """给 bay.auth 挂独立 StreamHandler；OFF 映射到 CRITICAL+1。"""
    log = logging.getLogger("bay.auth")
    for handler in list(log.handlers):
        log.removeHandler(handler)
    level = os.getenv("BAY_AUTH_LOG", "INFO").upper()
    log.setLevel(logging.CRITICAL + 1 if level == "OFF" else level)
    log.propagate = False
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    log.addHandler(handler)


@asynccontextmanager
async def api_life(app):
    configure_auth_log()
    app.state.store = ProfileStore(database())
    app.state.presence = Presence()
    app.state.data = catalog()
    app.state.catalog = Response(
        content=json.dumps(app.state.data, ensure_ascii=False),
        media_type="application/json",
    )
    try:
        yield
    finally:
        app.state.store.engine.dispose()
        app.state.presence.close()


def cookie_name(req):
    scope = "local" if hasattr(req.app.state, "world") else "online"
    client = "admin" if req.headers.get("x-bay-client") == "admin" else "game"
    return f"bay_{scope}_{client}"


def token(req):
    return req.cookies.get(cookie_name(req), "")


def record_timing(req, section, started):
    timing = getattr(req.state, "timing", None)
    if timing is None:
        timing = {}
        req.state.timing = timing
    timing[section] = round((time.perf_counter() - started) * 1000, 1)
    return timing


def auth(req: Request):
    key = token(req)
    started = time.perf_counter()
    account = req.app.state.store.session(key) if key else None
    record_timing(req, "session", started)
    if not account:
        raise HTTPException(401, "请先登录")
    return account


def admin(user=Depends(auth)):
    if not user["admin"]:
        raise HTTPException(403, "需要管理员权限")
    return user


def cookie(req, response, name, value, age):
    secure = (
        os.getenv("BAY_SECURE_COOKIE", "").lower() in ("1", "true")
        or req.url.scheme == "https"
    )
    response.set_cookie(
        name, value, max_age=age, httponly=True, samesite="lax", secure=secure, path="/"
    )


def live(req):
    if hasattr(req.app.state, "world"):
        return req.app.state.world.summary()
    return req.app.state.presence.read()


def queue_limit():
    try:
        return max(0, int(os.getenv("BAY_QUEUE_LIMIT", "64")))
    except ValueError:
        return 64


def room_mode_counts(snapshot):
    counts = {}
    for agent in (snapshot or {}).get("agents", []) or []:
        mode = agent.get("driverMode") or "rules"
        counts[mode] = counts.get(mode, 0) + 1
    return counts


def live_all(req):
    """按运行模式聚合全部线路的在线/容量与快照（设计 §4.2）。"""
    if hasattr(req.app.state, "world"):
        world = req.app.state.world
        summary = world.summary()
        room = summary.get("room") or os.getenv("BAY_ROOM", "breeze")
        online = len(summary["residents"])
        capacity = world.capacity
        rooms = [
            {
                "room": room,
                "online": online,
                "capacity": capacity,
                "status": "full" if online >= capacity else "open",
                "wsPath": room_path(room),
                "updated": summary.get("at"),
                "deepseek": bool(summary.get("deepseek")),
                "driver": driver_counts(summary.get("agents", [])),
            }
        ]
        return {"rooms": rooms, "snapshots": {room: summary}}
    presence = req.app.state.presence
    rooms = presence.rooms()
    snapshots = {
        r["room"]: presence.read(r["room"])
        for r in rooms
        if r["status"] not in ("offline", "unconfigured")
    }
    return {"rooms": rooms, "snapshots": snapshots}


def all_agents(req):
    """跨线路聚合全部被调度角色（后台 /admin/agents 的 roster）。"""
    data = live_all(req)
    rows = []
    for room, snapshot in data["snapshots"].items():
        for agent in snapshot.get("agents", []) or []:
            rows.append({**agent, "room": room})
    return rows


@router.get("/health")
def health(req: Request):
    data = live_all(req)
    rooms = data["rooms"]
    snaps = data["snapshots"]
    return {
        "status": "ok",
        "online": sum(r["online"] for r in rooms),
        "world_available": any(bool(s.get("at")) for s in snaps.values()),
        "version": VERSION,
        "rooms": rooms,
    }


@router.get("/rooms")
def rooms(req: Request):
    presence = req.app.state.presence
    listing = presence.rooms()
    recommended = presence.recommend(None, "player") or room_list()[0][0]
    fallback = os.getenv("BAY_SHARD_FALLBACK", "1") != "0"
    return {
        "rooms": listing,
        "recommended": recommended,
        "queue": {"size": presence.queue_size(), "limit": queue_limit()},
        "shardFallback": fallback,
    }


@router.get("/admin/rooms")
def admin_rooms(req: Request, user=Depends(admin)):
    presence = req.app.state.presence
    data = live_all(req)
    snaps = data["snapshots"]
    listing = []
    for r in presence.rooms():
        item = dict(r)
        snap = snaps.get(r["room"])
        if snap:
            item["driverModes"] = room_mode_counts(snap)
        listing.append(item)
    return {
        "rooms": listing,
        "queue": {"size": presence.queue_size(), "limit": queue_limit()},
        "shardFallback": os.getenv("BAY_SHARD_FALLBACK", "1") != "0",
    }


@router.get("/world")
async def world_data(req: Request):
    return req.app.state.catalog


@router.get("/auth/me")
def me(req: Request):
    key = token(req)
    return dict(
        user=req.app.state.store.session(key) if key else None,
        guests=getattr(req.app.state, "guests", False),
    )


def login(req, response, credentials, first=None):
    store = req.app.state.store
    started = time.perf_counter()
    key = store.authenticate(credentials, first)
    record_timing(req, "authenticate", started)
    started = time.perf_counter()
    account = store.session(key)
    record_timing(req, "session", started)
    if req.headers.get("x-bay-client") == "admin" and not account["admin"]:
        store.logout(key)
        raise HTTPException(403, "需要管理员权限")
    cookie(req, response, cookie_name(req), key, lifetime)
    return account


@router.post("/auth/register", status_code=201)
def register(req: Request, response: Response, credentials: Registration):
    chosen = credentials.character_name
    if chosen is None and len(credentials.username) > NAME_MAX:
        raise HTTPException(
            422,
            "用户名超过 16 个字符，请在 character_name 中填写 1–16 个字符的角色显示名",
        )
    owner = req.cookies.get("bay_owner")
    profile = req.app.state.store.get(owner) if owner else None
    if not profile:
        profile = Profile(
            name=chosen or credentials.username,
            id="Leo",
            style=req.app.state.data["styles"]["presets"]["Leo"],
        )
    elif chosen:
        profile = profile.model_copy(update={"name": chosen})
    account = login(req, response, credentials, profile)
    response.delete_cookie("bay_owner")
    return account


@router.post("/auth/login")
def signin(req: Request, response: Response, credentials: Credentials):
    return login(req, response, credentials)


@router.post("/auth/logout")
def logout(req: Request, response: Response):
    req.app.state.store.logout(token(req))
    response.delete_cookie(cookie_name(req))
    return {"ok": True}


@router.post("/characters")
def create(req: Request, profile: Profile, user=Depends(auth)):
    if len(user["characters"]) >= 8:
        raise HTTPException(409, "最多可创建八个角色")
    return req.app.state.store.select_character(user, token(req), profile=profile)


@router.post("/characters/{character_id}/select")
def select(req: Request, character_id: str, user=Depends(auth)):
    return req.app.state.store.select_character(user, token(req), character_id)


@router.get("/profile")
def profile(req: Request) -> Profile | None:
    if token(req):
        account = req.app.state.store.session(token(req))
        if account:
            return next(
                v["profile"]
                for v in account["characters"]
                if v["character_id"] == account["active"]
            )
    owner = req.cookies.get("bay_owner")
    return req.app.state.store.get(owner) if owner else None


@router.put("/profile")
def save(req: Request, response: Response, profile: Profile) -> Profile:
    store = req.app.state.store
    if token(req):
        store.update(auth(req), profile)
    else:
        if not getattr(req.app.state, "guests", False):
            raise HTTPException(401, "请先登录")
        owner = req.cookies.get("bay_owner")
        if not owner or not store.get(owner):
            owner = secrets.token_urlsafe(32)
        store.save(owner, profile)
        cookie(req, response, "bay_owner", owner, 365 * 86400)
    return profile


def enqueue(req, response, user, character, room):
    presence = req.app.state.presence
    limit = queue_limit()
    existing = presence.queue_position(character)
    if existing is None and presence.queue_size() >= limit:
        raise HTTPException(503, "所有线路均已满，请稍后再试")
    queue_id, position = presence.queue_add(character, room or "")
    response.status_code = 202
    return {
        "queued": True,
        "queueId": queue_id,
        "position": position,
        "size": presence.queue_size(),
        "limit": limit,
    }


@router.post("/tickets")
def ticket(req: Request, response: Response, body: TicketRequest, user=Depends(auth)):
    started = time.perf_counter()
    presence = req.app.state.presence
    rooms = presence.rooms()
    configured = {r["room"] for r in rooms if r["status"] != "unconfigured"}
    if body.room and body.room not in configured:
        raise HTTPException(422, "线路不存在")
    room = body.room
    character = body.character_id or user["active"]
    if not body.character_id:
        pass
    elif character not in [x["character_id"] for x in user["characters"]]:
        raise HTTPException(404, "角色不存在")
    if not room and body.spectate:
        room = room_list()[0][0]
    if not room and not body.spectate:
        room = presence.recommend(character, body.kind)
        if room is None:
            record_timing(req, "issue", started)
            return enqueue(req, response, user, character, "")
    grant = req.app.state.store.issue(
        user, token(req), body, room=room, spectate=body.spectate
    )
    record_timing(req, "issue", started)
    return grant


@router.post("/queue")
def queue_enqueue(
    req: Request, response: Response, body: QueueRequest, user=Depends(auth)
):
    presence = req.app.state.presence
    rooms = presence.rooms()
    configured = {r["room"] for r in rooms if r["status"] != "unconfigured"}
    if body.room and body.room not in configured:
        raise HTTPException(422, "线路不存在")
    character = user["active"]
    limit = queue_limit()
    existing = presence.queue_position(character)
    if existing is None and presence.queue_size() >= limit:
        raise HTTPException(503, "队列已满，请稍后再试")
    queue_id, position = presence.queue_add(character, body.room or "")
    response.status_code = 200
    return {
        "queueId": queue_id,
        "position": position,
        "size": presence.queue_size(),
        "limit": limit,
    }


@router.get("/queue/{queue_id}")
def queue_status(req: Request, queue_id: str, user=Depends(auth)):
    presence = req.app.state.presence
    found = presence.queue_find(queue_id)
    if not found:
        raise HTTPException(404, "排队已过期或不存在")
    character, room = found
    if character not in [x["character_id"] for x in user["characters"]]:
        raise HTTPException(404, "排队已过期或不存在")
    presence.touch_queue(character, queue_id)
    position = presence.queue_position(character)
    size = presence.queue_size()
    rooms = [r for r in presence.rooms() if r["status"] in ("open", "full")]
    target = None
    if room:
        match = next((r for r in rooms if r["room"] == room), None)
        if match and match["status"] == "open":
            target = room
    else:
        target = presence.recommend(character, "player")
    ready = bool(position == 1 and target)
    if not ready:
        return {"state": "queued", "position": position, "size": size}
    request = TicketRequest(kind="player", character_id=character)
    grant = req.app.state.store.issue(
        user, token(req), request, room=target, spectate=False
    )
    presence.queue_pop(character)
    return {
        "state": "ready",
        "room": target,
        "ticket": {
            "ticket": grant["ticket"],
            "v": 2,
            "room": grant.get("room", target),
        },
    }


@router.delete("/queue/{queue_id}")
def queue_leave(req: Request, queue_id: str, user=Depends(auth)):
    presence = req.app.state.presence
    found = presence.queue_find(queue_id)
    if not found:
        raise HTTPException(404, "排队已过期或不存在")
    character, _ = found
    if character not in [x["character_id"] for x in user["characters"]]:
        raise HTTPException(404, "排队已过期或不存在")
    presence.queue_pop(character)
    return {"ok": True}


@router.get("/admin/economy")
def economy(req: Request, order: str = "", user=Depends(admin)):
    return overview(req.app.state.store.engine, order)


@router.get("/admin/overview")
def dashboard(req: Request, user=Depends(admin)):
    data = live_all(req)
    world = dict(live(req))
    world["rooms"] = data["rooms"]
    world["snapshots"] = data["snapshots"]
    return {**req.app.state.store.dashboard(), "world": world}


@router.put("/admin/reports/{report_id}")
def review(req: Request, report_id: str, change: ReportDecision, user=Depends(admin)):
    return req.app.state.store.review(user, report_id, change.status)


@router.put("/admin/accounts/{account_id}")
def status(req: Request, account_id: str, change: StatusChange, user=Depends(admin)):
    return req.app.state.store.status(user, account_id, change.disabled)


def owned(character_id: str, user=Depends(auth)):
    if not any(row["character_id"] == character_id for row in user["characters"]):
        raise HTTPException(404, "角色不存在")
    return character_id


@router.get("/characters/{character_id}/{section}")
def agent_info(
    req: Request,
    section: Literal["agent", "memories", "relationships", "life-report"],
    q: str = "",
    offset: int = 0,
    k=Depends(owned),
):
    return agency.report(req.app.state.store.engine, k, section, q[:80], max(0, offset))


@router.put("/characters/{character_id}/agent")
def agent_policy(req: Request, body: agency.Policy, k=Depends(owned)):
    engine = req.app.state.store.engine
    agency.save_policy(engine, k, body)
    if body.room:
        agency.assign_room(engine, k, body.room)
    return agency.report(engine, k, "agent")


@router.put("/characters/{character_id}/memories/{mid}")
def revise(req: Request, mid: str, body: agency.Edit, k=Depends(owned)):
    return agency.edit(req.app.state.store.engine, k, mid, body)


@router.delete("/characters/{character_id}/memories/{mid}")
def forget(req: Request, mid: str, k=Depends(owned)):
    return agency.edit(req.app.state.store.engine, k, mid, None)


@router.get("/admin/agents")
def agents(req: Request, user=Depends(admin)):
    return {
        **agency.metrics(req.app.state.store.engine),
        "roster": all_agents(req),
        "local": hasattr(req.app.state, "guests"),
    }


@router.put("/admin/agents")
def configure_agents(req: Request, body: agency.Options, user=Depends(admin)):
    if body.models and hasattr(req.app.state, "guests"):
        raise HTTPException(422, "单机版仅使用本地自动调度")
    agency.control(req.app.state.store.engine, user, body)
    return agents(req, user)


@router.get("/admin/npcs")
def npc_roster(req: Request, user=Depends(admin)):
    data = live_all(req)
    return {
        **npcs.overview(
            req.app.state.store.engine, live(req), rooms=data["rooms"]
        ),
        "local": hasattr(req.app.state, "guests"),
    }


@router.post("/admin/npcs/control")
def npc_control(req: Request, body: npcs.Control, user=Depends(admin)):
    return npcs.update(req.app.state.store.engine, user, body)


@router.get("/admin/npcs/{key}")
def npc_detail(req: Request, key: npcs.Preset, user=Depends(admin)):
    return npcs.overview(req.app.state.store.engine, live(req), key)


@router.put("/admin/npcs/{key}")
def npc_edit(req: Request, key: npcs.Preset, body: npcs.Settings, user=Depends(admin)):
    return npcs.update(
        req.app.state.store.engine,
        user,
        npcs.Control(action="permissions", ids=[key]),
        body,
    )


def register_api(app):
    app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def invalid(req, exc):
        return JSONResponse({"detail": "参数不合法，请检查账号、密码或角色配置"}, 422)


app = application("Breeze Bay API", api_life)
register_api(app)
