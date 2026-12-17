"""Durable supervision, first-person experiences and per-world inference accounting."""

import time
from typing import Literal
import sqlalchemy as sa
from fastapi import HTTPException
from pydantic import Field
from .models import Payload
from .life import LOCALS
from .store import users, characters, entries, uid, now, audit

meta = sa.MetaData()
C = sa.Column


def bucket(name):
    return sa.Table(
        "bay_agent_" + name,
        meta,
        C("id", sa.String, primary_key=True),
        C("value", sa.JSON, nullable=False),
    )


profiles, policies, runtime, goals, settings = map(
    bucket, ("profiles", "policies", "runtime", "goals", "settings")
)
events = sa.Table(
    "bay_agent_events",
    meta,
    C("id", sa.String, primary_key=True),
    C("owner", sa.String, index=True),
    C("stamp", sa.BigInteger, index=True),
    C("detail", sa.JSON),
)
memories = sa.Table(
    "bay_agent_memories",
    meta,
    C("id", sa.String, primary_key=True),
    C("owner", sa.String, index=True),
    C("stamp", sa.BigInteger),
    C("value", sa.JSON),
)
sa.Index("ix_agent_memories_timeline", memories.c.owner, memories.c.stamp)
sa.Index("ix_agent_events_timeline", events.c.owner, events.c.stamp)
relations = sa.Table(
    "bay_agent_relationships",
    meta,
    C("owner", sa.String, primary_key=True),
    C("peer", sa.String, primary_key=True),
    C("value", sa.JSON),
)
usage = sa.Table(
    "bay_agent_usage",
    meta,
    C("id", sa.String, primary_key=True),
    C("owner", sa.String),
    C("stamp", sa.BigInteger, index=True),
    C("status", sa.String),
    C("tokens", sa.Integer),
    C("cost", sa.Float),
    C("ms", sa.Integer),
)
rooms = sa.Table(
    "bay_agent_rooms",
    meta,
    C("character", sa.String, primary_key=True),
    C("room", sa.String, nullable=False),
    C("lease_owner", sa.String, nullable=False),
    C("lease_until", sa.BigInteger, nullable=False),
    C("updated", sa.BigInteger, nullable=False),
)
sa.Index("ix_agent_rooms_room", rooms.c.room)


class Policy(Payload):
    enabled: bool = False
    persona: str = Field(default="", max_length=400)
    wish: str = Field(default="", max_length=240)
    explore: bool = True
    chat: bool = True
    meet: bool = True
    ride: bool = True
    friends: bool = False
    dm: bool = False
    work: bool = False
    buy: bool = False
    trade: bool = False
    visit: bool = False
    daily: int = Field(default=0, ge=0, le=1000000)
    reserve: int = Field(default=0, ge=0, le=1000000)
    room: str | None = Field(default=None, max_length=32)


class Options(Payload):
    stopped: bool = False
    models: bool = False
    hourly: int = Field(default=600, ge=0, le=600)
    parallel: int = Field(default=4, ge=1, le=16)
    dayCost: float = Field(default=0, ge=0, le=100000)
    inputPrice: float = Field(default=0, ge=0, le=10000)
    outputPrice: float = Field(default=0, ge=0, le=10000)
    paused: list[str] = Field(default_factory=list, max_length=64)


class Edit(Payload):
    text: str = Field(min_length=1, max_length=300)
    pinned: bool
    visibility: Literal["private", "shared", "public", "personal"]


def insert(c, t):
    if c.dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        from sqlalchemy.dialects.postgresql import insert
    return insert(t)


def put(c, t, k, v):
    c.execute(
        insert(c, t)
        .values(id=k, value=v)
        .on_conflict_do_update(index_elements=["id"], set_={"value": v})
    )


def get(c, t, k, default=None):
    return c.scalar(sa.select(t.c.value).where(t.c.id == k)) or default


def initialize(engine):
    meta.create_all(engine)
    with engine.begin() as c:
        c.execute(
            insert(c, settings)
            .values(id="world", value=Options().model_dump())
            .on_conflict_do_nothing()
        )


def locked(c):
    if c.dialect.name == "sqlite":
        c.exec_driver_sql("BEGIN IMMEDIATE")
    return c.scalar(
        sa.select(settings.c.value).where(settings.c.id == "world").with_for_update()
    )


def day_start(t):
    return int((t + 28800) // 86400) * 86400 - 28800


def spent(c, k, stamp):
    return -int(
        c.scalar(
            sa.select(sa.func.sum(entries.c.amount)).where(
                entries.c.character == k,
                entries.c.kind == "auto",
                entries.c.amount < 0,
                entries.c.created >= day_start(stamp),
            )
        )
        or 0
    )


def save_policy(engine, k, p):
    with engine.begin() as c:
        locked(c)
        if (
            p.enabled
            and sum(
                v["enabled"]
                for key, v in c.execute(sa.select(policies))
                if key != k and key not in LOCALS
            )
            >= 24
        ):
            raise HTTPException(409, "常驻角色已满，请先释放一个托管名额")
        put(c, policies, k, p.model_dump())


def roster(engine, room=None):
    with engine.connect() as c:
        rows = c.execute(
            sa.select(
                policies.c.id, policies.c.value, characters.c.payload, users.c.disabled
            ).select_from(
                policies.join(characters, policies.c.id == characters.c.id).join(
                    users, characters.c.owner == users.c.id
                )
            )
        )
        result = {k: (v, profile, disabled) for k, v, profile, disabled in rows}
        if room is not None:
            owned = {
                r.character: r.room
                for r in c.execute(sa.select(rooms))
            }
            result = {
                k: v
                for k, v in result.items()
                if owned.get(k, room) == room
            }
        return get(c, settings, "world"), result


def claim(engine, k, room, owner, until, force=False, prefix=None):
    """原子抢租约：同一角色同一时刻只被一个进程持有；force=True 直接覆盖。

    prefix 为该进程实例前缀（hostname:pid:）；同进程内的另一个 Director 可接管
    （同一时刻只允许一个进程持有，见设计 §5.5）。
    """
    t = now()
    with engine.begin() as c:
        stmt = insert(c, rooms).values(
            character=k, room=room, lease_owner=owner, lease_until=until, updated=t
        )
        update = dict(
            room=room, lease_owner=owner, lease_until=until, updated=t
        )
        if force:
            stmt = stmt.on_conflict_do_update(index_elements=["character"], set_=update)
        else:
            cond = rooms.c.lease_until < t
            if prefix:
                cond = sa.or_(cond, rooms.c.lease_owner.like(prefix + "%"))
            stmt = stmt.on_conflict_do_update(
                index_elements=["character"],
                set_=update,
                where=cond,
            )
        result = c.execute(stmt.returning(rooms.c.character)).first()
        return bool(result)


def alive(engine, owner, keys, t=None):
    """返回 keys 中当前仍由 owner 持有且未过期的角色集合。"""
    t = now() if t is None else t
    if not keys:
        return set()
    with engine.connect() as c:
        return set(
            c.scalars(
                sa.select(rooms.c.character).where(
                    rooms.c.character.in_(list(keys)),
                    rooms.c.lease_owner == owner,
                    rooms.c.lease_until >= t,
                )
            )
        )


def release(engine, owner, keys):
    """优雅退出时立即释放本进程持有的租约（lease_until 置 0）。"""
    if not keys:
        return
    with engine.begin() as c:
        c.execute(
            rooms.update()
            .where(
                rooms.c.character.in_(list(keys)),
                rooms.c.lease_owner == owner,
            )
            .values(lease_until=0, updated=now())
        )


def renew(engine, owner, keys, until):
    if not keys:
        return
    with engine.begin() as c:
        c.execute(
            rooms.update()
            .where(rooms.c.character.in_(list(keys)), rooms.c.lease_owner == owner)
            .values(lease_until=until, updated=now())
        )


def owns(engine, k, owner, t=None):
    t = now() if t is None else t
    with engine.connect() as c:
        row = c.execute(sa.select(rooms.c.lease_owner, rooms.c.lease_until).where(rooms.c.character == k)).first()
        return bool(row and row.lease_owner == owner and row.lease_until >= t)


def room_of(engine, k):
    with engine.connect() as c:
        return c.scalar(sa.select(rooms.c.room).where(rooms.c.character == k))


def assign_room(engine, k, room, name=""):
    """只更新/插入角色归属线路，不动 lease_owner/lease_until。"""
    if not room:
        return
    t = now()
    with engine.begin() as c:
        stmt = insert(c, rooms).values(
            character=k, room=room, lease_owner="", lease_until=0, updated=t
        ).on_conflict_do_update(
            index_elements=["character"],
            set_=dict(room=room, updated=t),
            where=rooms.c.lease_until < t,
        )
        c.execute(stmt)


def control(engine, user, config):
    if config.models and not (
        config.dayCost and config.inputPrice and config.outputPrice
    ):
        raise HTTPException(422, "请先设置每日费用上限及输入、输出价格")
    with engine.begin() as c:
        old = locked(c)
        put(c, settings, "world", config.model_dump())
        changed = [k for k, v in config.model_dump().items() if old[k] != v]
        c.execute(
            audit.insert().values(
                id=uid(),
                actor=user["username"],
                target="agents",
                event="托管设置 · " + " / ".join(changed),
                created=now(),
            )
        )


def report(engine, k, section, q="", offset=0):
    with engine.connect() as c:
        if section == "relationships":
            return [
                dict(peer=r.peer, **r.value)
                for r in c.execute(sa.select(relations).where(relations.c.owner == k))
            ]
        if section == "memories":
            stmt = sa.select(memories).where(memories.c.owner == k)
            if q:
                stmt = stmt.where(
                    memories.c.value["text"].as_string().contains(q, autoescape=True)
                )
            return [
                dict(id=r.id, stamp=r.stamp, **r.value)
                for r in c.execute(
                    stmt.order_by(
                        memories.c.value["pinned"].as_boolean().desc(),
                        memories.c.stamp.desc(),
                    )
                    .offset(offset)
                    .limit(40)
                )
            ]
        if section == "life-report":
            history = c.execute(
                sa.select(events)
                .where(events.c.owner == k)
                .order_by(events.c.stamp.desc())
                .offset(offset)
                .limit(40)
            )
            return [dict(id=r.id, stamp=r.stamp, **r.detail) for r in history]
        return dict(
            policy=get(c, policies, k, Policy().model_dump()),
            state=get(c, runtime, k, {}),
            goal=get(c, goals, k, {}),
            profile=get(c, profiles, k, {}),
            spent=spent(c, k, now()),
        )


def edit(engine, k, mid, change):
    with engine.begin() as c:
        row = c.execute(
            sa.select(memories)
            .where(memories.c.owner == k, memories.c.id == mid)
            .with_for_update()
        ).first()
        if not row:
            raise HTTPException(404, "记忆不存在")
        if change:
            v = {**row.value, **change.model_dump(), "source": "本人修订"}
            c.execute(memories.update().where(memories.c.id == mid).values(value=v))
            c.execute(
                events.update()
                .where(events.c.id == mid)
                .values(detail=dict(text=v["text"], kind="修订"))
            )
        else:
            for t in (memories, events):
                c.execute(t.delete().where(t.c.id == mid))
        # Invalidate any pending inference that used the previous retrieval.
        put(c, settings, "memory:" + k, {"rev": uid()})
    return {"ok": True}


def load(engine, k):
    with engine.connect() as c:
        return (
            get(c, profiles, k, {}),
            get(c, runtime, k, {}),
            get(c, goals, k, {}),
            {
                r.peer: r.value
                for r in c.execute(sa.select(relations).where(relations.c.owner == k))
            },
        )


def recall(engine, k, needle, peer=None, channel="private"):
    # Public speech never receives private, personal or shared evidence.
    with engine.connect() as c:
        stmt = sa.select(memories).where(memories.c.owner == k)
        if channel != "private":
            visibility = memories.c.value["visibility"].as_string()
            allowed = visibility == "public"
            if channel == "direct" and peer:
                bond = (
                    c.scalar(
                        sa.select(relations.c.value).where(
                            relations.c.owner == k, relations.c.peer == peer
                        )
                    )
                    or {}
                )
                allowed = sa.or_(
                    allowed,
                    sa.and_(
                        visibility == "shared",
                        memories.c.value["peer"].as_string() == peer,
                    ),
                )
                if bond.get("trust", 0) >= 60:
                    allowed = sa.or_(allowed, visibility == "personal")
            stmt = stmt.where(allowed)
        facts = [
            dict(r.value, stamp=r.stamp)
            for r in c.execute(
                stmt.order_by(
                    memories.c.value["pinned"].as_boolean().desc(),
                    memories.c.stamp.desc(),
                ).limit(120)
            )
        ]
        rev = get(c, settings, "memory:" + k)

    def grams(s):
        return set(zip(s, s[1:]))

    # Fold repeated experiences on read, so edits do not leave stale summaries.
    grouped = {}
    for v in facts:
        match = (v["source"], v["text"], v["peer"], v["visibility"])
        if match not in grouped:
            grouped[match] = dict(v, count=0)
        grouped[match]["count"] += 1
    hint = grams(needle)
    topics = (
        "咖啡 拿铁 饮料",
        "鲜花 雏菊 花店",
        "旅行 明信片 邮局 寄信",
        "送件 配送 取件 订单",
        "约见 相处 朋友 拜访",
    )

    def topics_for(text):
        return {
            group for group in topics if any(word in text for word in group.split())
        }

    interests = topics_for(needle)
    t = now()

    def score(v):
        return (
            8 * v["pinned"]
            + 4 * bool(peer and v["peer"] == peer)
            + v["importance"]
            + len(hint & grams(v["text"]))
            + 2 * len(interests & topics_for(v["text"]))
            + 1 / (1 + max(0, t - v["stamp"]) / 3600)
        )

    return [
        v["source"]
        + " · "
        + v["text"]
        + (f"（共{v['count']}次）" if v["count"] > 1 else "")
        for v in sorted(grouped.values(), key=score, reverse=True)[:5]
    ], rev


def save(engine, states, logs, links):
    with engine.begin() as c:
        for k, (profile, state, goal) in states.items():
            for t, v in ((profiles, profile), (runtime, state), (goals, goal)):
                put(c, t, k, v)
        for (k, peer), v in links.items():
            c.execute(
                insert(c, relations)
                .values(owner=k, peer=peer, value=v)
                .on_conflict_do_update(
                    index_elements=["owner", "peer"], set_={"value": v}
                )
            )
        for k, mid, stamp, kind, v in logs:
            c.execute(
                insert(c, events)
                .values(
                    id=mid,
                    owner=k,
                    stamp=stamp,
                    detail=dict(kind=kind, text=v["text"], **v.get("decision", {})),
                )
                .on_conflict_do_nothing()
            )
            c.execute(
                insert(c, memories)
                .values(id=mid, owner=k, stamp=stamp, value=v)
                .on_conflict_do_nothing()
            )


def prune(engine):
    with engine.begin() as c:
        cutoff = now() - 30 * 86400
        c.execute(events.delete().where(events.c.stamp < cutoff))
        c.execute(
            memories.delete().where(
                memories.c.stamp < cutoff,
                memories.c.value["pinned"].as_boolean().is_(False),
                memories.c.value["importance"].as_integer() < 3,
            )
        )
        c.execute(usage.delete().where(usage.c.stamp < cutoff))


def reserve(engine, k, size, feedback=None):
    with engine.begin() as c:
        cfg = locked(c)
        t = now()
        if (
            not cfg["models"]
            or cfg["stopped"]
            or k in cfg["paused"]
            or (k in LOCALS and not get(c, policies, k, {}).get("model"))
        ):
            return
        calls = c.scalar(
            sa.select(sa.func.count())
            .select_from(usage)
            .where(usage.c.stamp > t - 3600)
        )
        cost = (
            c.scalar(
                sa.select(sa.func.sum(usage.c.cost)).where(
                    usage.c.stamp >= day_start(t)
                )
            )
            or 0
        )
        ceiling = ((size + 512) * cfg["inputPrice"] + 500 * cfg["outputPrice"]) / 1e6
        if calls >= cfg["hourly"] or cost + ceiling > cfg["dayCost"]:
            if feedback is not None:
                feedback["error"] = (
                    "达到每小时限额" if calls >= cfg["hourly"] else "今日剩余预算不足"
                )
            return
        key = uid()
        c.execute(
            usage.insert().values(
                id=key, owner=k, stamp=t, status="pending", tokens=0, cost=ceiling, ms=0
            )
        )
        return key, cfg


def account(engine, reservation, status, started, tokens):
    key, cfg = reservation
    fields = dict(status=status, ms=int(1000 * (time.monotonic() - started)))
    if tokens and "prompt_tokens" in tokens and "completion_tokens" in tokens:
        fields.update(
            tokens=tokens["prompt_tokens"] + tokens["completion_tokens"],
            cost=(
                tokens["prompt_tokens"] * cfg["inputPrice"]
                + tokens["completion_tokens"] * cfg["outputPrice"]
            )
            / 1e6,
        )
    with engine.begin() as c:
        c.execute(usage.update().where(usage.c.id == key).values(**fields))


def metrics(engine):
    with engine.connect() as c:
        t = now()
        rows = c.execute(
            sa.select(usage.c.status, usage.c.ms, usage.c.tokens).where(
                usage.c.stamp > t - 3600
            )
        ).all()
        cost = (
            c.scalar(
                sa.select(sa.func.sum(usage.c.cost)).where(
                    usage.c.stamp >= day_start(t)
                )
            )
            or 0
        )
        return dict(
            options=get(c, settings, "world"),
            calls=len(rows),
            cost=cost,
            tokens=sum(r.tokens for r in rows),
            failed=sum(r.status not in ("ok", "pending") for r in rows),
            latency=round(sum(r.ms for r in rows) / max(1, len(rows))),
        )
