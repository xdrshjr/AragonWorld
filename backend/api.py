"""Account and operations routes. No simulation is run by the separate API service."""

from contextlib import asynccontextmanager
from fastapi import APIRouter, Request, Response, HTTPException, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import os
import secrets
import json

from .models import Profile, TicketRequest, StatusChange, Credentials
from .store import ProfileStore, lifetime
from .common import Presence, application, catalog, database

router = APIRouter(prefix="/api")


@asynccontextmanager
async def api_life(app):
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


def auth(req: Request):
    key = token(req)
    account = req.app.state.store.session(key) if key else None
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


@router.get("/health")
def health(req: Request):
    state = live(req)
    return {
        "status": "ok",
        "online": len(state["residents"]),
        "world_available": bool(state["at"]),
        "version": "0.2.0",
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
    key = store.authenticate(credentials, first)
    account = store.session(key)
    if req.headers.get("x-bay-client") == "admin" and not account["admin"]:
        store.logout(key)
        raise HTTPException(403, "需要管理员权限")
    cookie(req, response, cookie_name(req), key, lifetime)
    return account


@router.post("/auth/register", status_code=201)
def register(req: Request, response: Response, credentials: Credentials):
    owner = req.cookies.get("bay_owner")
    profile = req.app.state.store.get(owner) if owner else None
    if not profile:
        profile = Profile(
            name=credentials.username[:16],
            id="Leo",
            style=req.app.state.data["styles"]["presets"]["Leo"],
        )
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


@router.post("/tickets")
def ticket(req: Request, body: TicketRequest, user=Depends(auth)):
    return req.app.state.store.issue(user, token(req), body)


@router.get("/admin/overview")
def dashboard(req: Request, user=Depends(admin)):
    return {**req.app.state.store.dashboard(), "world": live(req)}


@router.put("/admin/accounts/{account_id}")
def status(req: Request, account_id: str, change: StatusChange, user=Depends(admin)):
    return req.app.state.store.status(user, account_id, change.disabled)


def register_api(app):
    app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def invalid(req, exc):
        return JSONResponse({"detail": "参数不合法，请检查账号、密码或角色配置"}, 422)


app = application("Breeze Bay API", api_life)
register_api(app)
