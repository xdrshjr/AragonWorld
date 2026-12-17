"""The six non-login citizens share the player ledger, homes and social graph."""

from typing import Literal
import sqlalchemy as sa
from fastapi import HTTPException
from pydantic import Field, model_validator
from . import agency_store as db
from .models import Payload, Preset
from .life import LOCALS
from .ledger import PROFESSIONS, SHIFTS
from .store import users, characters, SYSTEM_OWNER, audit, now, uid

ROLES = dict(zip(LOCALS, PROFESSIONS, strict=True))
WORKPLACES = {v[2] for v in PROFESSIONS.values()}
CAPS = {
    "explore",
    "chat",
    "friends",
    "meet",
    "work",
    "buy",
    "trade",
    "visit",
    "ride",
    "dm",
    "model",
}


class Settings(db.Policy):
    profession: str
    workplace: str
    model: bool = True
    enabled: Literal[True] = True
    work: bool = True
    friends: bool = True
    dm: bool = True
    trade: bool = True
    buy: bool = True
    visit: bool = True
    daily: int = Field(default=60, ge=0, le=1000000)
    reserve: int = Field(default=5, ge=0, le=1000000)
    revision: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def valid(self):
        if (
            self.profession not in SHIFTS
            or self.workplace not in WORKPLACES
            or SHIFTS[self.profession]["end"] == self.workplace
        ):
            raise ValueError("工作地点无效或与交付点重复")
        return self


class Control(Payload):
    action: Literal["pause", "resume", "replan", "permissions"]
    ids: list[Preset] = Field(min_length=1, max_length=6)
    changes: dict[str, bool] = Field(default_factory=dict)


def defaults(k):
    role = ROLES[k]
    return Settings(profession=role, workplace=SHIFTS[role]["start"]).model_dump()


def seed(engine, profiles):
    with engine.begin() as c:
        db.locked(c)
        c.execute(
            db.insert(c, users)
            .values(
                id=SYSTEM_OWNER,
                username="@system:town",
                disabled=True,
                hash="!",
                created=now(),
            )
            .on_conflict_do_nothing()
        )
        for k, p in profiles.items():
            c.execute(
                db.insert(c, characters)
                .values(
                    id=k, owner=SYSTEM_OWNER, payload=p.model_dump_json(), created=now()
                )
                .on_conflict_do_nothing()
            )
            c.execute(
                db.insert(c, db.policies)
                .values(id=k, value=defaults(k))
                .on_conflict_do_nothing()
            )


def update(engine, user, cmd, settings=None):
    if set(cmd.changes) - CAPS or (
        cmd.action == "permissions" and not cmd.changes and not settings
    ):
        raise HTTPException(422, "请选择要修改的能力")
    with engine.begin() as c:
        cfg = db.locked(c)
        paused = set(cfg["paused"])
        for k in sorted(set(cmd.ids)):
            old = db.get(c, db.policies, k, defaults(k))
            if settings and old["revision"] != settings.revision:
                raise HTTPException(409, "配置已更新，请重新打开")
            new = settings.model_dump() if settings else dict(old)
            if cmd.action == "pause":
                paused.add(k)
            elif cmd.action == "resume":
                paused.discard(k)
            elif cmd.action == "permissions":
                new.update(cmd.changes)
            if cmd.action in ("replan", "permissions"):
                new["revision"] += 1
                db.put(c, db.policies, k, new)
            fields = " / ".join(
                field
                for field in new
                if old.get(field) != new[field] and field != "revision"
            )
            c.execute(
                audit.insert().values(
                    id=uid(),
                    actor=user["username"],
                    event="NPC " + cmd.action + " " + fields,
                    target=k,
                    created=now(),
                )
            )
        cfg["paused"] = sorted(paused)
        db.put(c, db.settings, "world", cfg)
    return {"ok": True}


def overview(engine, live, only=None, rooms=None):
    if only and only not in LOCALS:
        raise HTTPException(404, "找不到系统居民")
    t = now()
    fresh = t - (live.get("at") or 0) < 6
    roster = {r["id"]: r for r in live.get("agents", []) if fresh}
    rows = []
    with engine.connect() as c:
        cfg = db.get(c, db.settings, "world")
        u = db.usage.c
        calls = {
            r.owner: r
            for r in c.execute(
                sa.select(
                    u.owner,
                    sa.func.max(u.stamp).label("last"),
                    sa.func.count().filter(u.stamp > t - 3600).label("calls"),
                    sa.func.sum(u.cost)
                    .filter(u.stamp >= db.day_start(t))
                    .label("cost"),
                    sa.func.max(u.stamp).filter(u.status == "ok").label("success"),
                )
                .where(u.owner.in_(LOCALS))
                .group_by(u.owner)
            )
        }
        for k, (name, *_) in LOCALS.items():
            if only and only != k:
                continue
            policy = db.get(c, db.policies, k, defaults(k))
            stats = calls.get(k)
            liveRow = roster.get(k, {})
            row = dict(
                id=k,
                name=name,
                policy=policy,
                runtime=liveRow,
                applied=liveRow.get("revision") == policy["revision"]
                and liveRow.get("running")
                == (not cfg["stopped"] and k not in cfg["paused"]),
                paused=k in cfg["paused"],
                spent=db.spent(c, k, t),
                calls=stats.calls if stats else 0,
                cost=(stats.cost or 0) if stats else 0,
                lastCall=stats.last if stats else None,
                lastSuccess=stats.success if stats else None,
            )
            if only:
                e = db.events.c
                row["history"] = [
                    dict(stamp=r.stamp, **r.detail)
                    for r in c.execute(
                        sa.select(db.events)
                        .where(e.owner == k, e.detail["kind"].as_string() == "决策")
                        .order_by(e.stamp.desc())
                        .limit(30)
                    )
                ]
                return row
            rows.append(row)
    return dict(
        rows=rows,
        rooms=rooms or [],
        stopped=cfg["stopped"],
        models=cfg["models"],
        ready=bool(fresh and live.get("deepseek")),
        professions={k: dict(name=v[0], **SHIFTS[k]) for k, v in PROFESSIONS.items()},
        places={
            k: v
            for k, v in zip(
                ["cafe", "florist", "post", "market", "mailbox1", "mailbox2"],
                ["咖啡馆", "花店", "邮局", "集市", "信箱一", "信箱二"],
            )
        },
    )
