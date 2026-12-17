"""One authoritative scheduler per town, independent of connected observers."""

import asyncio
from dataclasses import dataclass, field
import logging
import math
import os
import random
import socket
import time
from uuid import uuid4

from . import agency_store as db
from .activities import pos, stop
from .autonomy import Decision, Line, TOPICS, TRAITS, decide, infer, options
from .brain import MODEL
from .common import primary_room
from .housing import DOOR
from .ledger import GOODS, JOBS, SHIFTS, PROFESSIONS, LIMIT
from . import npcs
from .life import LOCALS
from .models import Profile, Join, HomeCommand, EconomyCommand, SocialCommand
from .store import uid
from .world import Resident, TownFull

FALLBACK_MAP = {
    "模型服务 HTTP 401": "模型密钥无效",
    "模型服务 HTTP 402": "模型余额不足",
    "模型服务 HTTP 429": "模型限流",
    "模型超时": "模型网络超时",
    "模型连接或返回格式异常": "模型响应无效",
    "达到每小时限额": "已用完本小时模型额度",
    "今日剩余预算不足": "当日模型预算不足",
    "未获得模型调用额度": "未获得模型额度",
}


def clean_fallback(text):
    """把原始失败文本映射为固定枚举，避免内部细节进入 WS 帧/日志。"""
    if not text:
        return ""
    if text in FALLBACK_MAP:
        return FALLBACK_MAP[text]
    return "模型响应无效"


@dataclass
class Mind:
    profile: dict
    bonds: dict
    goal: dict
    due: float = 0
    model_due: float = 0
    pending: asyncio.Task | None = None
    target: str = ""
    generation: int = 0
    step: Decision | None = None
    attempts: int = 0
    reply: tuple | None = None
    last: str = ""
    offline: int = 0
    changed: int = 0
    feedback: dict = field(default_factory=dict)
    source: str = "本地规则"
    fallback: str = ""
    last_call: float = 0
    started: float = 0
    heartbeat: int = 0
    recent: list = field(default_factory=list)

    def reset(self):
        if self.pending:
            self.pending.cancel()
            self.pending = None
        self.started = self.model_due = 0
        self.fallback = ""
        self.source = "本地规则"
        self.step = self.reply = None
        self.goal = {}
        self.attempts = 0
        self.due = 0
        self.target = ""


class Director:
    def __init__(self, w, instance=None):
        self.w = w
        self.engine = w.recovery.store.engine
        self.room = os.getenv("BAY_ROOM", "breeze")
        self.instance = instance or (
            f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"
        )
        self.prefix = self.instance.rsplit(":", 1)[0] + ":"
        self.primary = self.room == primary_room()
        self.locals = {}
        self.minds = {}
        self.policies = {}
        self.config = db.Options().model_dump()
        self.dirty = set()
        self.links = {}
        self.logs = []
        self.next_call = 0
        self.next_save = 0
        self.next_prune = 0
        self.ready = False
        self.recent_invitations = {}
        self.allow_models = True

    def actors(self):
        return {**self.locals, **self.w.social.online}

    def active(self, k):
        return not self.config["stopped"] and k not in self.config["paused"]

    async def bind(self, p, force=False):
        k = p.character
        if not await asyncio.to_thread(
            db.claim,
            self.engine,
            k,
            self.room,
            self.instance,
            db.now() + 15,
            force,
            self.prefix,
        ):
            return False
        profile, state, goal, bonds = await asyncio.to_thread(db.load, self.engine, k)
        if not profile:
            profile = dict(
                persona=random.choice(TRAITS),
                wish=random.choice(
                    [
                        "认识更多朋友",
                        "找到最喜欢的角落",
                        "收集小镇故事",
                        "过充实的每一天",
                    ]
                ),
                habits={},
                mood="好奇",
                reflection="",
            )
        m = self.minds[k] = Mind(
            profile,
            bonds,
            goal,
            due=time.monotonic() + random.uniform(1, 4),
            offline=state.get("offline", 0),
            changed=state.get("changed", db.now()),
        )
        p.epoch = state.get("epoch", 0) + 1
        if k in self.locals and state.get("point") and self.w.free(*state["point"]):
            p.x, p.z = state["point"]
        if goal and goal.get("action") in ("visit", "work", "rest", "home"):
            m.step = Decision.model_validate(goal)
        else:
            m.goal = {}
        m.heartbeat = db.now()
        self.dirty.add(k)
        return True

    async def start(self):
        profiles = {
            k: Profile(id=k, name=v[0], style=self.w.presets[k])
            for k, v in LOCALS.items()
        }
        await asyncio.to_thread(npcs.seed, self.engine, profiles)
        if self.primary:
            for key, profile in profiles.items():
                point = self.w.life.npcs[key]
                p = Resident(
                    profile,
                    "agent",
                    point["x"],
                    point["z"],
                    uid="npc:" + key,
                    character=key,
                    autonomous=True,
                )
                if not await self.bind(p, force=True):
                    continue
                self.locals[key] = p
                self.w.actions.citizens[p.uid] = p
                await self.w.social.connect(p)
                await self.w.economy.connect(p)
        await self.sync()
        self.locals_tick(time.monotonic(), 0)
        self.ready = True

    def locals_tick(self, now, dt):
        life = self.w.life
        for k, p in self.locals.items():
            if p.autonomous and not self.w.actions.walk(p, now, dt):
                p.advance(now, dt, self.w.housing.space(p))
            life.active[k] = DOOR if p.room else pos(p)
            policy = self.policies[k]
            entry = life.npcs[k]
            place = p.activity.place
            state = self.driver_state(k, p)
            entry.update(
                x=round(life.active[k][0], 3),
                z=round(life.active[k][1], 3),
                indoor=bool(p.room),
                riding=p.riding,
                paused=not p.autonomous,
                profession=PROFESSIONS[policy["profession"]][0],
                driver=self.driver(k, p),
                driverMode=state["mode"],
                driverReason=state["reason"],
                y=p.y,
                yaw=p.facing,
                action=p.motion,
                status="暂停托管"
                if not p.autonomous
                else "在室内"
                if p.room
                else p.activity.intent
                or ("思考中" if self.minds[k].pending else "稍作休息"),
                where="住宅"
                if p.room
                else life.points[place]["name"]
                if place in life.points
                else "街区",
            )
        if not self.primary:
            # TownLife.update 在 active 为空时每 tick 重建 npc 字典，这里补写展示字段。
            for entry in life.npcs.values():
                entry.update(
                    paused=True,
                    driver="主线路居民",
                    driverMode="paused",
                    driverReason="主线路居民",
                )

    def block_reason(self, k, policy):
        """把不调用模型的原因显式化（固定中文枚举），见设计 §4.3。"""
        if not self.config["models"] and not self.allow_models:
            return "单机版仅使用本地规则"
        if not self.config["models"]:
            return "后台未开启自动模型调用"
        if not policy.get("model", True):
            return "该角色未授权模型规划"
        if not self.w.brain.key:
            return "服务端未配置模型密钥"
        if not self.config["hourly"]:
            return "每小时自动调用额度为零"
        if self.config["models"] and self.config.get("dayCost", 0) <= 0:
            return "未设置每日模型费用上限"
        m = self.minds.get(k)
        if m and m.fallback in ("已用完本小时模型额度", "当日模型预算不足"):
            return m.fallback
        return None

    def global_block(self):
        """全镇层面的阻断原因（不含按角色的授权），供 state.ai.blocked 使用。"""
        if not self.config["models"] and not self.allow_models:
            return "单机版仅使用本地规则"
        if not self.config["models"]:
            return "后台未开启自动模型调用"
        if not self.w.brain.key:
            return "服务端未配置模型密钥"
        if not self.config["hourly"]:
            return "每小时自动调用额度为零"
        if self.config.get("dayCost", 0) <= 0:
            return "未设置每日模型费用上限"
        return None

    def driver_state(self, k, p):
        m = self.minds.get(k)
        if not p.autonomous:
            return {
                "mode": "paused" if k in self.locals else "manual",
                "label": "已暂停" if k in self.locals else "手动",
                "reason": None,
            }
        if m is None:
            return {"mode": "idle", "label": "未绑定", "reason": None}
        if m.pending:
            return {"mode": "thinking", "label": "思考中", "reason": None}
        if db.now() - m.heartbeat > 10:
            return {"mode": "error", "label": "调度异常", "reason": "调度心跳超时"}
        policy = self.policies.get(k, {})
        reason = self.block_reason(k, policy)
        if reason:
            return {"mode": "rules", "label": "本地规则", "reason": reason}
        if m.fallback:
            return {"mode": "rules", "label": "本地规则", "reason": m.fallback}
        if m.source == "DeepSeek":
            return {"mode": "model", "label": "模型（DeepSeek）", "reason": None}
        return {"mode": "rules", "label": "本地规则", "reason": None}

    def driver(self, k, p):
        """旧词表映射（冻结，兼容后台 Npcs.tsx / Agents.tsx / test_npcs.py）。"""
        state = self.driver_state(k, p)
        return {
            "paused": "已暂停",
            "manual": "手动",
            "idle": "未绑定",
            "thinking": "思考中",
            "error": "调度异常",
            "model": "DeepSeek",
            "rules": "本地降级" if state["reason"] else "本地规则",
        }[state["mode"]]

    def overview(self):
        rows = []
        for k, p in self.actors().items():
            m = self.minds.get(k)
            if not m:
                continue
            state = self.driver_state(k, p)
            rows.append(
                dict(
                    id=k,
                    name=p.profile.name,
                    kind="系统居民"
                    if k in self.locals
                    else "托管"
                    if p.autonomous
                    else "等待重连"
                    if p.grace
                    else "外部 Agent"
                    if p.kind == "agent" or p.activity.control == "remote"
                    else "真人",
                    connected=bool(p.session),
                    running=p.autonomous and db.now() - m.heartbeat <= 10,
                    driver=self.driver(k, p),
                    driverMode=state["mode"],
                    driverReason=state["reason"],
                    revision=self.policies.get(k, {}).get("revision"),
                    fallback=(
                        "全镇已关闭自动调用"
                        if not self.config["models"]
                        else "未授权模型"
                        if not self.policies.get(k, {}).get("model", True)
                        else "服务端未配置模型"
                        if not self.w.brain.key
                        else "每小时额度为零"
                        if not self.config["hourly"]
                        else m.fallback
                    ),
                    heartbeat=m.heartbeat,
                    goal=m.goal.get("goal", "") if k in self.locals else "",
                    coins=self.w.economy.views.get(k, {}).get("coins", 0),
                    friends=sum(
                        v["status"] == "friend"
                        for v in self.w.social.views.get(k, {})
                        .get("contacts", {})
                        .values()
                    ),
                    paused=not self.active(k),
                    intent=p.activity.intent or "休息",
                    last=m.changed,
                    failures=m.attempts,
                    position="室内" if p.room else f"{p.x:.1f}, {p.z:.1f}",
                )
            )
        return rows

    def private(self, p):
        k = p.character
        m = self.minds.get(k)
        state = self.driver_state(k, p)
        return dict(
            control="autonomous" if p.autonomous else p.activity.control,
            agency=dict(
                epoch=p.epoch,
                enabled=k in self.policies,
                paused=not self.active(k),
                goal=m.goal if m else {},
                thinking=bool(m and m.pending),
            ),
            ai={
                "mode": state["mode"],
                "label": state["label"],
                "reason": state["reason"],
                "model": MODEL,
                "configured": bool(self.w.brain.key),
                "global": {
                    "enabled": bool(self.config["models"]),
                    "reason": self.block_reason(k, self.policies.get(k, {})),
                    "hourly": self.config["hourly"],
                },
            },
        )

    def remember(
        self, p, kind, text, peer="", visibility="private", importance=1, source="亲历"
    ):
        k = p.character
        if k not in self.minds:
            return
        m = self.minds[k]
        m.changed = db.now()
        m.last = text
        if kind == "对话" and source == "听说":
            m.profile["social"] = max(0, m.profile.get("social", 50) - 5)
        m.recent = [*m.recent[-3:], kind]
        self.logs.append(
            (
                k,
                uid(),
                db.now(),
                kind,
                dict(
                    text=text[:300],
                    peer=peer,
                    visibility=visibility,
                    pinned=False,
                    source=source,
                    importance=importance,
                ),
            )
        )
        self.dirty.add(k)

    def bond(self, p, q, event, good=True):
        k, peer = p.character, q.character
        if k not in self.minds or not peer or peer == k:
            return
        b = self.minds[k].bonds
        old = b.get(peer, {})
        delta = random.randint(1, 5) if good else -2
        b[peer] = dict(
            name=q.profile.name,
            count=old.get("count", 0) + 1,
            trust=max(0, min(100, old.get("trust", 10) + delta)),
            affinity=max(-100, min(100, old.get("affinity", 0) + delta)),
            last=db.now(),
            change=delta,
            event=event,
        )
        self.links[k, peer] = b[peer]
        self.remember(p, "相处", q.profile.name + " · " + event, peer, "shared", 2)

    def encounter(self, p, key, topic):
        q = self.locals[key]
        self.bond(p, q, topic)
        self.bond(q, p, topic)
        m = self.minds[key]
        if p.character and q.autonomous and self.policies[key]["chat"]:
            m.reply = (p.character, topic, 1)
            m.due = time.monotonic() + 2

    def wait_for_visitor(self, key, now):
        p = self.locals[key]
        if not p.autonomous or p.room or p.activity.meeting:
            return
        stop(p)
        self.minds[key].due = max(self.minds[key].due, now + 30)
        p.activity.intent = "等候来访的朋友"

    def hear(self, p, text, now, target=None):
        self.remember(p, "发言", text)
        close = [
            q
            for q in self.peers(p).values()
            if q.autonomous
            and (not target or q.character == target)
            and self.policies.get(q.character, {}).get("chat")
            and math.dist(pos(p), pos(q)) <= 4
            and (target or not q.activity.route)
        ]
        if not close or not p.character:
            return
        peer = min(close, key=lambda q: math.dist(pos(q), pos(p)))
        m = self.minds[peer.character]
        if target and not peer.activity.meeting and not m.pending:
            stop(peer)
            m.step = None
            m.started = 0
            m.goal = {}
            peer.activity.intent = "听" + p.profile.name + "说话"
        if target or not m.reply:
            m.reply = (p.character, text, 1)
            m.due = now + 2

    def observe(self, p, cmd):
        if not p.character or p.character not in self.minds:
            return
        op = getattr(cmd, "action", cmd.type)
        if op in (
            "open",
            "close",
            "input",
            "message",
            "say",
            "talk",
            "think",
            "report",
        ):
            return
        if cmd.type in (
            "home",
            "economy",
            "social",
            "interact",
            "meet",
            "navigate",
            "counter",
        ):
            text = p.activity.notice
            if cmd.type == "economy":
                reply = self.w.economy.views.get(p.character, {}).get("reply")
                if reply:
                    text = reply["text"]
            if text:
                self.remember(p, "手动操作", text)

    def switch(self, p, auto, reason):
        k = p.character
        p.epoch += 1
        m = self.minds[k]
        m.reset()
        self.w.economy.clear(k)
        if p.activity.control != "manual" or p.activity.meeting or p.activity.pending:
            self.w.actions.finish(p, reason)
        stop(p)
        p.activity.intent = ""
        p.activity.place = None
        p.autonomous = auto
        if auto and not self.policies.get(k, {}).get("ride", False):
            p.riding = False
        p.grace = 0
        p.activity.note(reason, True)
        self.remember(p, "控制权", reason)

    def drive(self, p, cmd, remote):
        k = p.character
        if remote or k not in self.minds:
            return True
        if cmd.type == "handoff":
            if k in self.policies and self.active(k) and p.kind == "player":
                self.switch(p, True, "已交还 Agent")
            else:
                p.activity.note("请先开启全天托管并等待设置生效")
            return False
        if not p.autonomous:
            return True
        moving = cmd.type == "input" and (cmd.x or cmd.z or cmd.wave)
        if moving or cmd.type == "takeover":
            self.switch(p, False, "已收回控制权")
            return bool(moving)
        if cmd.type != "input":
            p.activity.note("正在观察，请先接管角色")
        return False

    async def reconnect(self, grant):
        if grant.get("room") not in (None, "", self.room):
            return None
        p = self.w.social.online.get(grant["id"])
        if not p:
            return
        if p.session or p.character not in self.policies or grant["kind"] != "player":
            raise ValueError("Character already in town")
        p.profile = Profile.model_validate_json(grant["payload"])
        p.session = grant["session"]
        p.outbox = asyncio.Queue(maxsize=1)
        p.grace = 0
        p.kind = "player"
        self.dirty.add(p.character)
        return p

    async def detach(self, p, explicit):
        k = p.character
        if k not in self.policies or not self.active(k):
            return False
        if not p.autonomous:
            self.w.housing.disconnect(p)
            self.switch(p, explicit, "已交还 Agent" if explicit else "等待玩家重新连接")
            if not explicit:
                p.grace = time.time() + 60
        p.session = None
        if p.character in self.w.social.views:
            self.w.social.views[k] = {**self.w.social.views[k], "thread": None}
        p.kind = "player"
        self.minds[k].offline = db.now()
        self.dirty.add(k)
        await self.flush()
        await self.w.recovery.flush(force=True)
        return True

    async def drop(self, p):
        self.w.housing.disconnect(p)
        self.w.economy.disconnect(p)
        self.w.social.disconnect(p)
        self.w.actions.disconnect(p)
        await self.w.recovery.flush(force=True)
        self.w.recovery.remove(p)
        await self.unbind(p)

    async def unbind(self, p):
        m = self.minds.get(p.character)
        if m:
            m.reset()
            self.dirty.add(p.character)
            await self.flush([p])
            self.minds.pop(p.character, None)

    async def sync(self):
        cfg, rows = await asyncio.to_thread(db.roster, self.engine, self.room)
        if not self.allow_models:
            cfg["models"] = False
        now = time.time()
        async with self.w.lock:
            old = self.policies
            self.policies = {
                k: v
                for k, (v, _, disabled) in rows.items()
                if v["enabled"] and (not disabled or k in self.locals)
            }
            prior = self.config
            self.config = cfg
            for k, p in self.actors().items():
                if k not in self.minds:
                    continue
                system = k in self.locals
                if system:
                    allowed = self.active(k)
                    if p.autonomous != allowed or (
                        k in old and old[k] != self.policies[k]
                    ):
                        if not allowed or not self.policies[k]["visit"]:
                            self.w.housing.disconnect(p)
                        self.switch(
                            p, allowed, "已按新配置规划" if allowed else "托管已暂停"
                        )
                        self.minds[k].due = time.monotonic()
                    elif prior["models"] != cfg["models"]:
                        self.minds[k].fallback = ""
                        self.minds[k].model_due = 0
                        if self.minds[k].pending:
                            self.minds[k].reset()
                    continue
                enabled = k in self.policies
                allowed = enabled and self.active(k)
                was_active = not prior["stopped"] and k not in prior["paused"]
                if prior["models"] and not cfg["models"] and self.minds[k].pending:
                    self.minds[k].reset()
                if old.get(k) != self.policies.get(k) or was_active != self.active(k):
                    if p.autonomous:
                        self.switch(
                            p, allowed, "托管设置已更新" if allowed else "托管已暂停"
                        )
                    elif (
                        allowed
                        and (k not in old or prior["stopped"] or k in prior["paused"])
                        and p.kind != "agent"
                    ):
                        self.switch(p, True, "开始自主生活")
                if not p.session:
                    if not allowed:
                        await self.drop(p)
                    elif p.grace and p.grace <= now:
                        self.switch(p, True, "重连等待结束，恢复自主生活")
                if k in rows and not p.session:
                    p.profile = Profile.model_validate_json(rows[k][1])
            for k in self.policies:
                if k in self.w.social.online or not self.active(k):
                    continue
                profile = Profile.model_validate_json(rows[k][1])
                try:
                    p = self.w.join(
                        Join(type="join", kind="player", **profile.model_dump())
                    )
                except (OverflowError, TownFull):
                    logging.getLogger("bay.ai").warning(
                        "room %s full; retry managed %s later", self.room, k
                    )
                    continue
                p.character = k
                try:
                    await self.w.social.connect(p)
                    await self.w.economy.connect(p)
                    data = await asyncio.to_thread(
                        self.w.recovery.store.load_progress, k
                    )
                    self.w.recovery.restore(p, data)
                    if not await self.bind(p):
                        self.w.social.disconnect(p)
                        self.w.economy.disconnect(p)
                        self.w.recovery.remove(p)
                        continue
                    p.autonomous = True
                    state = await asyncio.to_thread(db.report, self.engine, k, "agent")
                    until = state["state"].get("grace", 0)
                    if until > now:
                        p.grace = until
                        p.autonomous = False
                except Exception:
                    self.w.social.disconnect(p)
                    self.w.economy.disconnect(p)
                    self.w.recovery.remove(p)
                    raise

    def renew(self):
        """续租本进程持有的全部角色（15 s 租约，每 0.6 s 续一次）。"""
        keys = list(self.minds)
        if keys:
            db.renew(self.engine, self.instance, keys, db.now() + 15)

    def _lost(self):
        keys = list(self.minds)
        if not keys:
            return set()
        alive = db.alive(
            self.engine,
            self.instance,
            [k for k in keys],
            db.now() - 1,
        )
        return set(keys) - alive

    async def flush(self, extra=()):
        self.renew()
        lost = self._lost()
        if lost:
            logging.getLogger("bay.ai").warning(
                "lease lost; unbind %s", sorted(lost)
            )
            for k in lost:
                m = self.minds.pop(k, None)
                if m:
                    m.reset()
                self.dirty.discard(k)
        states = {}
        for k, p in {**self.actors(), **{p.character: p for p in extra}}.items():
            if k not in self.dirty or k not in self.minds:
                continue
            m = self.minds[k]
            state = dict(
                epoch=p.epoch,
                point=pos(p) if not p.room else DOOR,
                offline=m.offline,
                changed=m.changed,
                grace=p.grace,
                auto=p.autonomous,
            )
            states[k] = (m.profile, state, m.goal)
        if states or self.logs or self.links:
            await asyncio.to_thread(db.save, self.engine, states, self.logs, self.links)
            self.dirty.clear()
            self.logs.clear()
            self.links.clear()

    def turn_order(self):
        # One ordered queue for planning and speech. With equal timestamps
        # an imminent reply comes first, then the initial stable roster order.
        def priority(pair):
            m = self.minds.get(pair[0])
            if not m:
                return float("inf")
            return m.last_call - (6 if m.reply else 0)

        return sorted(
            ((k, p) for k, p in self.actors().items() if k in self.minds),
            key=priority,
        )

    async def run(self):
        while True:
            try:
                await self.sync()
                self.renew()
                now = time.monotonic()
                async with self.w.lock:
                    if not self.w.recovery.retry:
                        for k, p in self.turn_order():
                            if not p.autonomous or not self.active(k):
                                continue
                            try:
                                await self.think(p, now)
                            except Exception:
                                logging.exception("Agent step failed")
                                self.minds[k].reset()
                                self.minds[k].due = now + 5
                    if now >= self.next_save:
                        await self.flush()
                        self.next_save = now + 2
                if now >= self.next_prune:
                    await asyncio.to_thread(db.prune, self.engine)
                    self.recent_invitations = {
                        k: v for k, v in self.recent_invitations.items() if v > now
                    }
                    self.next_prune = now + 3600
            except Exception:
                logging.exception("Agent scheduler will retry")
            await asyncio.sleep(0.6)

    async def close(self):
        pending = [m.pending for m in self.minds.values() if m.pending]
        for t in pending:
            t.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        async with self.w.lock:
            self.dirty.update(self.minds)
            await self.flush()
            await self.w.recovery.flush(force=True)
        db.release(self.engine, self.instance, list(self.minds) + list(self.locals))

    def peers(self, p):
        return {
            k: q
            for k, q in self.actors().items()
            if p is not q
            and (k not in self.locals or q.autonomous)
            and p.room == q.room
            and not self.w.social.blocked(p, q)
            and math.dist(pos(p), pos(q)) <= 10
        }

    def context(self, p):
        k = p.character
        m = self.minds[k]
        policy = self.policies.get(k, {})
        wallet = self.w.economy.views.get(k, {})
        offer = wallet.get("offer")
        people = {
            peer: dict(
                name=q.profile.name,
                distance=round(math.dist(pos(p), pos(q)), 1),
                status=self.w.social.status(k, peer),
                friend=self.w.social.status(k, peer) == "friend",
                bond=m.bonds.get(peer),
            )
            for peer, q in self.peers(p).items()
        }
        return dict(
            name=p.profile.name,
            persona=policy.get("persona") or m.profile["persona"],
            wish=policy.get("wish") or m.profile["wish"],
            time=self.w.life.time,
            place="家里" if p.room else "街区",
            people=people,
            habits=m.profile["habits"],
            mood=m.profile["mood"],
            energy=m.profile.get("energy", 80),
            social=m.profile.get("social", 50),
            reflection=m.profile["reflection"],
            recent=m.recent,
            places={key: v["name"] for key, v in self.w.life.points.items()}
            if not p.room and policy.get("explore", True)
            else {},
            actions=options(policy, k in self.locals),
            bag=wallet.get("bag", {}),
            coins=wallet.get("coins", 0),
            profession=policy.get("profession"),
            workplace=policy.get("workplace"),
            jobs={
                key: v["title"]
                for key, v in (JOBS | SHIFTS).items()
                if key in JOBS or key == policy.get("profession")
            }
            if wallet.get("completed", 0) < LIMIT
            else {},
            goods={key: v["name"] for key, v in GOODS.items()},
            offer=offer if offer and offer["buyer"] == k else None,
            invited=k in self.w.housing.invites,
        )

    def ask(self, p, ctx, now, peer=""):
        m = self.minds[p.character]
        if (
            not self.policies.get(p.character, {}).get("model", True)
            or not self.w.brain.key
            or not self.config["models"]
            or now < self.next_call
            or not self.config["hourly"]
        ):
            return False
        if sum(bool(n.pending) for n in self.minds.values()) >= self.config["parallel"]:
            return False
        if not peer and now < m.model_due:
            return False
        m.last_call = now
        m.fallback = ""
        self.next_call = now + 3600 / self.config["hourly"]
        m.model_due = now + random.uniform(35, 65)
        m.generation = p.epoch
        m.target = peer
        m.feedback = {}
        m.pending = asyncio.create_task(
            infer(
                self.engine, self.w.brain.key, p.character, ctx, bool(peer), m.feedback
            )
        )
        return True

    async def think(self, p, now):
        k = p.character
        m = self.minds[k]
        a = p.activity
        policy = self.policies.get(k, {})
        m.heartbeat = db.now()
        if not p.autonomous or not self.active(k):
            return
        if (
            m.step
            and m.started
            and now - m.started > 90
            and not a.meeting
            and not m.pending
        ):
            stop(p)
            return self.finish(p, "行动超时，重新选择目标", now, False)
        if a.pending or p.grace:
            return
        if a.meeting:
            meeting = a.meeting
            if not meeting.accepted and meeting.guest == p.uid:
                if (
                    policy.get("meet")
                    and policy.get("explore")
                    and random.random() < 0.87
                ):
                    self.w.actions.meet(
                        p,
                        self.w.actions.nav.places[meeting.place],
                        meeting.host,
                        False,
                        now,
                    )
                else:
                    self.w.actions.finish(p, "这次先不约啦")
            elif (
                meeting.ready
                and not meeting.coop
                and (
                    meeting.host == p.uid
                    or self.w.actions.people[meeting.host].autonomous
                )
            ):
                self.w.actions.interact(
                    p, self.w.actions.nav.places[meeting.place], now
                )
            m.due = now + 3
            return
        if a.route:
            return
        if now < m.due:
            # Free model slots should also reach residents whose rule-based
            # rest interval straddles the slot. Never interrupt a current task.
            if (
                now >= self.next_call
                and now >= m.model_due
                and self.config["models"]
                and not (m.step or m.pending or p.room or m.reply)
                and a.intent != "等候来访的朋友"
                and not self.w.economy.views[k].get("job")
                and self.ask(p, self.context(p), now)
            ):
                m.due = now
            return
        if not m.pending and not m.step:
            m.source = "本地规则"
        ctx = self.context(p)
        if m.pending:
            if not m.pending.done():
                return
            task, m.pending = m.pending, None
            result = task.result()
            if m.generation != p.epoch:
                return
            if not result:
                m.fallback = clean_fallback(
                    m.feedback.get("error", "未获得模型调用额度")
                )
                m.source = "本地规则"
            if result:
                m.fallback = ""
                with self.engine.connect() as c:
                    rev = db.get(c, db.settings, "memory:" + k)
                decision, revision = result
                if rev == revision:
                    if isinstance(decision, Line):
                        m.source = "DeepSeek"
                        return await self.speak(p, m.target, decision.text, now)
                    if decision.action in ctx["actions"]:
                        m.source = "DeepSeek"
                        m.step = decision
                        m.profile["reflection"] = decision.reflection
            if m.target:
                m.target = ""
                return await self.execute(p, m.step, now, False)
            if not m.step:
                m.step = decide(ctx, k if k in self.locals else "", m.profile)
        if m.reply and not m.step:
            peer, phrase, depth = m.reply
            if peer in ctx["people"] and "chat" in ctx["actions"]:
                m.step = Decision(
                    goal="回应身边的朋友",
                    reason="刚刚听到对方说话",
                    action="chat",
                    target=peer,
                )
            else:
                m.reply = None
        if not m.step:
            job = self.w.economy.views.get(k, {}).get("job")
            if job and policy.get("work") and not p.room and policy.get("explore"):
                m.step = Decision(
                    goal="完成已接的配送",
                    reason="订单还在进行中",
                    action="work",
                    item=job["key"],
                )
            elif p.room:
                await self.home(p, "exit")
                m.due = now + 2
                return
            elif policy.get("friends") and (
                requests := [
                    peer
                    for peer, v in self.w.social.views[k]["contacts"].items()
                    if v["status"] == "incoming"
                ]
            ):
                other = requests[0]
                affinity = m.bonds.get(other, {}).get("affinity", 0)
                accept = random.random() < max(0.1, min(0.95, 0.65 + affinity / 100))
                await self.social(p, "accept" if accept else "decline", other)
                m.due = now + 5
                return
            elif self.ask(p, ctx, now):
                return
            else:
                m.step = decide(ctx, k if k in self.locals else "", m.profile)
        if not m.started:
            m.started = now
        m.goal = m.step.model_dump()
        self.dirty.add(k)
        if m.step.action not in ctx["actions"]:
            return self.finish(p, "能力未开启", now, False)
        await self.execute(p, m.step, now, True)

    def finish(self, p, text, now, good=True, pause=None):
        m = self.minds[p.character]
        if m.step and good:
            action = m.step.action
            m.profile["energy"] = min(
                100,
                max(
                    0,
                    m.profile.get("energy", 80)
                    + (20 if action in ("rest", "home") else -4),
                ),
            )
            m.profile["social"] = min(
                100,
                max(
                    0,
                    m.profile.get("social", 50)
                    + (-15 if action in ("chat", "dm", "meet") else 4),
                ),
            )
            if m.step.action == "visit":
                m.profile["favorite"] = max(
                    m.profile["habits"], key=m.profile["habits"].get, default=""
                )
        if p.character in self.locals and m.step:
            # Keep private conversations and personal memory out of the operations log.
            result = (
                ("已发送私信" if good else "私信未送达")
                if m.step.action == "dm"
                else text
            )
            self.remember(p, "决策", result)
            self.logs[-1][-1]["decision"] = dict(
                goal=m.step.goal,
                reason=m.step.reason,
                action=m.step.action,
                source=m.source,
                ok=good,
            )
        m.started = 0
        m.attempts = 0 if good else m.attempts + 1
        m.step = None
        m.target = ""
        if m.attempts >= 3:
            m.reply = None
            m.profile["mood"] = "想换个方向"
        elif good:
            m.profile["mood"] = random.choice(["轻松", "期待", "愉快", "好奇"])
        m.due = now + (
            pause
            if pause is not None
            else random.uniform(10, 28)
            if good
            else min(20, 3 * m.attempts)
        )
        self.remember(p, "生活" if good else "计划调整", text)
        if not p.activity.meeting:
            p.activity.intent = ""
        m.goal = {}

    def go(self, p, point, now, label, near=1):
        if math.dist(pos(p), point) <= near:
            return False
        if p.character in self.policies and not self.policies[p.character]["explore"]:
            self.finish(p, "未开启探索", now, False)
            return True
        nav = self.w.housing.navigation(p)
        route = nav.path(pos(p), point)
        if not route and p.riding:
            p.riding = False
            route = self.w.housing.navigation(p).path(pos(p), point)
        if not route:
            self.finish(p, "前方不通，换个目标", now, False)
            return True
        p.activity.route = route
        p.activity.place = None
        p.activity.intent = "前往" + label
        p.activity.dirty = True
        return True

    async def home(self, p, op, target=None):
        cmd = HomeCommand(type="home", action=op, target=target)
        await self.w.housing.act(p, cmd, time.monotonic())
        return p.activity.notice

    async def social(self, p, op, target, text=None):
        cmd = SocialCommand(type="social", action=op, target=target, text=text)
        await self.w.social.act(p, cmd, time.monotonic())
        self.remember(p, "社交", p.activity.notice, target)
        return p.activity.notice

    async def order(self, p, op, **fields):
        cmd = EconomyCommand(type="economy", action=op, request=uid(), **fields)
        await self.w.economy.act(p, cmd, time.monotonic())
        result = self.w.economy.views[p.character]["reply"]
        self.remember(p, "账本", result["text"], importance=3)
        return result["ok"], result["text"]

    async def speak(self, p, peer, line, now):
        k = p.character
        m = self.minds[k]
        direct = m.step.action == "dm"
        q = self.peers(p).get(peer)
        if not q or (not direct and math.dist(pos(p), pos(q)) > 4):
            m.reply = None
            return self.finish(p, "对方走远了", now, False)
        if direct:
            if k in self.locals and peer not in self.locals:
                self.recent_invitations[k, peer, "dm"] = now + 300
            result = await self.social(p, "message", peer, line)
            return self.finish(p, result, now, result == "私信已发送")
        p.facing = math.atan2(q.x - p.x, q.z - p.z)
        p.wave_until = now + 1.6
        self.w.actions.say(p, line, now)
        self.bond(p, q, "主动聊天")
        self.bond(q, p, "听到问候")
        depth = m.reply[2] if m.reply and m.reply[0] == peer else 0
        m.reply = None
        other = self.minds.get(peer)
        if (
            other
            and q.autonomous
            and not other.reply
            and depth < 3
            and not q.activity.route
            and not q.activity.meeting
        ):
            other.reply = (k, line, depth + 1)
            other.due = now + random.uniform(2, 4)
        self.remember(p, "对话", line, peer, "shared", 2)
        self.remember(q, "对话", line, k, "shared", 2, "听说")
        self.finish(
            p, "和" + q.profile.name + "聊了几句", now, pause=6 if depth < 3 else 20
        )

    def approach_peer(self, p, q, now):
        if math.dist(pos(p), pos(q)) <= 4:
            return False
        # Mutual pursuit has a single mover. The partner waits at a stable endpoint.
        other = self.minds.get(q.character)
        if (
            q.autonomous
            and other
            and other.step
            and other.step.action in ("chat", "offer")
            and other.step.target == p.character
        ):
            if q.activity.route or p.character > q.character:
                self.minds[p.character].due = now + 1
                p.activity.intent = "等候" + q.profile.name
                return True
        return self.go(p, pos(q), now, q.profile.name, 4)

    async def execute(self, p, d, now, can_ask):
        k = p.character
        m = self.minds[k]
        life = self.w.life
        a = p.activity
        op, target, item = d.action, d.target, d.item
        q = self.peers(p).get(target)
        wallet = self.w.economy.views.get(k, {})

        def fail(reason="情况变了，稍后再试"):
            self.finish(p, reason, now, False)

        if (
            k in self.locals
            and op in ("friend", "meet", "invite", "offer", "dm")
            and target not in self.locals
        ):
            # Leave the recipient in control and avoid repeated prompts after a refusal.
            invitation = (k, target, op)
            if self.recent_invitations.get(invitation, 0) > now:
                return fail("给对方留些时间")
        if not self.policies.get(k, {}).get("ride", True) and p.riding:
            p.riding = False
        if op == "rest":
            self.finish(p, "在街区休息片刻", now, pause=random.uniform(12, 35))
            return
        if op == "visit":
            if target not in life.points or p.room:
                return fail()
            place = life.points[target]
            if self.go(p, (place["x"], place["z"]), now, place["name"]):
                return
            a.place = target
            habits = m.profile["habits"]
            habits[target] = habits.get(target, 0) + 1
            self.finish(p, "到访" + place["name"], now, pause=random.uniform(20, 48))
            a.intent = (
                "在工作地点休息"
                if k in LOCALS and target == self.policies[k]["workplace"]
                else "在" + place["name"] + "休息"
            )
            return
        if op in ("chat", "dm", "meet", "friend", "offer") and not q:
            return fail("对方已离开附近")
        if op in ("chat", "dm"):
            if op == "dm" and self.w.social.status(k, target) != "friend":
                return fail()
            if op == "chat" and self.approach_peer(p, q, now):
                return
            reply = m.reply[1] if m.reply and m.reply[0] == target else ""
            if can_ask and self.ask(
                p,
                dict(
                    name=p.profile.name,
                    peer=target,
                    other=q.profile.name,
                    direct=op == "dm",
                    heard=reply,
                    occupation=PROFESSIONS[self.policies[k]["profession"]][0]
                    if k in self.locals
                    else "",
                    persona=self.policies[k].get("persona") or m.profile["persona"],
                    place="街区" if not p.room else "家中",
                ),
                now,
                target,
            ):
                return
            topic = next((t for t in TOPICS if t[0] in reply), random.choice(TOPICS))
            if reply and m.reply[2] >= 2:
                text = random.choice(
                    [
                        "下回再聊，我先去转转。",
                        "记住啦，回头见！",
                        "听你这么说，我也想去看看了。",
                    ]
                )
            elif not reply and m.bonds.get(target, {}).get("count", 0) > 2:
                text = "又见面啦！" + topic[1]
            else:
                text = topic[2] if reply else topic[1]
            return await self.speak(p, target, text, now)
        if op == "meet":
            if not self.policies[k]["explore"]:
                return fail("尚未允许外出")
            if p.room:
                return fail()
            p.riding = False
            place = random.choice(list(self.w.actions.nav.places.values()))
            if k in self.locals and target not in self.locals:
                self.recent_invitations[invitation] = now + 300
            result = self.w.actions.meet(p, place, q.uid, False, now)
            return self.finish(p, result, now, bool(a.meeting))
        if op == "friend":
            result = await self.social(p, "request", target)
            if k in self.locals and target not in self.locals:
                self.recent_invitations[invitation] = now + 1800
            return self.finish(p, result, now, result == "好友申请已发送")
        if op == "ride":
            return self.finish(
                p, await self.home(p, "park" if p.riding else "ride"), now
            )
        if op in ("home", "invite", "join"):
            if op == "join" and k not in self.w.housing.invites:
                return fail("邀请已过期")
            if not p.room:
                if self.go(p, DOOR, now, "海湾公寓"):
                    return
                owner = self.w.housing.invites[k][0] if op == "join" else None
                result = await self.home(p, "enter", owner)
                if not p.room:
                    return fail(result)
            if op == "invite":
                if target not in self.w.social.online:
                    return fail()
                if k in self.locals and target not in self.locals:
                    self.recent_invitations[invitation] = now + 300
                result = await self.home(p, "invite", target)
                return self.finish(
                    p,
                    result,
                    now,
                    result.startswith("已邀请"),
                    pause=100 if result.startswith("已邀请") else 5,
                )
            return self.finish(
                p, "回到家中" if p.room == k else "来朋友家做客", now, pause=45
            )
        if p.room:
            return fail()
        if op == "work":
            job = wallet["job"]
            if not job:
                if item not in JOBS and item != self.policies[k].get("profession"):
                    return fail()
                ok, result = await self.order(p, "start", item=item)
                if not ok:
                    return fail(result)
                job = self.w.economy.views[k]["job"]
            spec = (JOBS | SHIFTS)[job["key"]]
            point = life.points[
                spec["end"] if job["picked"] else job.get("start", spec["start"])
            ]
            if self.go(p, (point["x"], point["z"]), now, point["name"]):
                return
            ok, result = await self.order(
                p, "deliver" if job["picked"] else "pickup", ref=job["id"]
            )
            if ok and not job["picked"]:
                return
            return self.finish(p, result, now, ok)
        if op == "buy":
            if item not in GOODS:
                return fail()
            shop = life.points[GOODS[item]["shop"]]
            if self.go(p, (shop["x"], shop["z"]), now, shop["name"]):
                return
        if op in ("buy", "use"):
            if item not in GOODS:
                return fail()
            ok, result = await self.order(p, op, item=item)
        elif op == "offer":
            if item not in GOODS or self.w.social.status(k, target) != "friend":
                return fail()
            if self.approach_peer(p, q, now):
                return
            if k in self.locals and target not in self.locals:
                self.recent_invitations[invitation] = now + 300
            ok, result = await self.order(
                p, op, item=item, price=d.price, target=target
            )
        elif op == "accept":
            offer = wallet["offer"]
            if not offer or offer["buyer"] != k:
                return fail()
            ok, result = await self.order(p, op, ref=offer["id"])
        else:
            return fail()
        self.finish(p, result, now, ok)
