"""All actions, including helper agents, advance on the town's single simulation loop."""

import asyncio
import math
import time
from dataclasses import dataclass, field
from uuid import uuid4

from .models import Join, Input
from .navigation import Navigation

RANGE = 1.45
RESULT = {
    "cafe": "领取了海盐拿铁",
    "bench": "在长椅旁歇了歇",
    "mailbox": "收到一张海风镇明信片",
}


@dataclass
class Meeting:
    host: str
    guest: str
    place: str
    deadline: float
    guide: bool = False
    accepted: bool = False
    wave: float | None = None
    replied: bool = False
    ready: bool = False
    task: str = field(default_factory=lambda: uuid4().hex)
    coop: bool = False
    signed: set[str] = field(default_factory=set)


@dataclass
class Activity:
    route: list = field(default_factory=list)
    place: str | None = None
    meeting: Meeting | None = None
    intent: str = ""
    control: str = "manual"
    remote: asyncio.Queue | None = None
    messages: list = field(default_factory=list)
    history: list = field(default_factory=list)
    receipts: dict = field(default_factory=dict)
    notice: str = ""
    sequence: int = 0
    dirty: bool = False
    memory: dict = field(default_factory=dict)
    events: list = field(default_factory=list)
    mission: object | None = None
    pending: dict | None = None
    stamps: int = 0
    award: dict | None = None
    last_award: dict | None = None
    talk_after: float = 0
    interact_after: float = 0
    plan_after: float = 0

    def trace(self, event, detail):
        self.events.append(
            dict(
                id=uuid4().hex,
                event=event,
                detail=detail,
                created=int(time.time() * 1000),
            )
        )
        self.events = self.events[-32:]
        self.dirty = True

    def note(self, text, log=False):
        self.notice = text
        self.sequence += 1
        if log:
            self.history = [*self.history[-23:], dict(at=int(time.time()), text=text)]
            self.dirty = True
        return text

    def receipt(self, request, result):
        if request:
            self.receipts[request] = result
            if len(self.receipts) > 16:
                del self.receipts[next(iter(self.receipts))]

    def private(self, now, uid=None):
        m = self.meeting
        return dict(
            route=self.route,
            place=self.place,
            control=self.control,
            intent=self.intent,
            notice=self.notice,
            sequence=self.sequence,
            history=self.history,
            receipts=self.receipts,
            memory=self.memory,
            plan=self.mission.description if self.mission else [],
            messages=[{**msg, "bubble": now < msg["until"]} for msg in self.messages],
            ready=bool(m and m.ready),
            coop=bool(m and m.coop),
            signed=bool(m and uid in m.signed),
            meeting=bool(m or self.pending),
            task=m.task if m else self.pending["task"] if self.pending else None,
            stamps=self.stamps,
            last_award=self.last_award,
            paused=bool(self.pending),
            invitation=m.host if m and not m.accepted else None,
        )


def pos(r):
    return (r.x, r.z)


def distance(r, place):
    return math.dist(pos(r), (place["x"], place["z"]))


def stop(r):
    r.dx = r.dz = r.move_until = r.wave_until = 0
    r.activity.route = []


class Activities:
    def __init__(self, world, data):
        self.world = world
        self.nav = Navigation(world, data)
        from collections import ChainMap

        self.citizens = {}
        self.people = ChainMap(world.residents, self.citizens)

    def say(self, r, text, now, target=None):
        msg = dict(
            id=uuid4().hex,
            uid=r.uid,
            character=r.character,
            name=r.profile.name,
            text=text,
            until=now + 4,
        )
        if getattr(self.world, "director", None) and not r.autonomous:
            self.world.director.hear(r, text, now, target)
        for p in self.people.values():
            if (
                p.room == r.room
                and math.dist(pos(r), pos(p)) <= 10
                and not self.world.social.blocked(r, p)
            ):
                p.activity.messages = [*p.activity.messages[-7:], msg]

    def finish(self, r, reason, keep_remote=False):
        m = r.activity.meeting
        ids = (m.host, m.guest) if m else (r.uid,)
        for uid in ids:
            p = self.people.get(uid)
            if not p:
                continue
            a = p.activity
            if m and a.meeting is not m:
                continue
            if a.mission:
                a.mission.cancel()
                a.mission = None
                a.trace("托管结束", reason)
            stop(p)
            a.meeting = a.place = None
            a.pending = None
            a.intent = ""
            if (p is not r or keep_remote) and a.remote is not None:
                a.note(reason, True)
                continue
            a.control = "manual"
            if a.remote is not None:
                if a.remote.full():
                    a.remote.get_nowait()
                a.remote.put_nowait(None)
            a.remote = None
            a.note(reason, True)
        if m and not m.guide and getattr(self.world, "director", None):
            host = self.people.get(m.host)
            guest = self.people.get(m.guest)
            if host and guest:
                for left, right in ((host, guest), (guest, host)):
                    self.world.director.bond(
                        left,
                        right,
                        "一起赴约" if "成功" in reason else "约见结束",
                        "成功" in reason,
                    )
        if m and m.guide:
            self.people.pop(m.guest, None)

    def disconnect(self, r):
        a = r.activity
        if a.meeting or a.route or a.pending or a.control != "manual":
            self.finish(r, r.profile.name + " 已离线，任务已取消，可重新约见")

    def act(self, r, cmd, now, remote=False):
        a = r.activity
        if isinstance(cmd, Input):
            if remote:
                return
            if cmd.x or cmd.z or cmd.wave:
                if a.control != "manual" or a.meeting or a.route or a.pending:
                    self.finish(r, "手动操作，任务已取消")
            r.accept(cmd, now)
            return
        if cmd.request and cmd.request in a.receipts:
            return
        result = self.command(r, cmd, now, remote)
        a.receipt(cmd.request, result)
        if cmd.type not in ("say", "emote"):
            a.dirty = True

    def command(self, r, cmd, now, remote):
        a = r.activity
        op = cmd.type
        if remote and op == "takeover":
            return a.note("只有玩家可以接管角色")
        if op in ("cancel", "takeover"):
            result = "已收回控制权" if op == "takeover" else "任务已取消"
            self.finish(r, result, keep_remote=remote)
            return result
        if remote and op not in (
            "navigate",
            "say",
            "interact",
            "meet",
            "emote",
            "talk",
            "counter",
        ):
            return a.note("未授权该动作")
        if r.room and (op not in ("navigate", "say", "emote") or cmd.place or cmd.npc):
            return a.note("请先回到街区")
        if r.riding and op not in ("navigate", "say", "emote"):
            return a.note("请先收起悬浮板")
        if a.pending:
            return a.note("伙伴暂时离线，可以等待或取消约见")
        if not remote and a.control != "manual":
            return a.note("请先接管角色")
        if op == "think":
            return self.world.brain.begin(r, cmd, now)
        if op == "talk":
            if a.route or a.meeting:
                return a.note("请先结束任务")
            return self.world.life.talk(r, cmd.npc, cmd.choice, now)
        if op == "counter":
            shop = self.world.life.shops.get(cmd.place)
            if not shop or distance(r, shop) > RANGE:
                return a.note("请靠近柜台")
            if a.route or a.meeting:
                return a.note("请先结束任务")
            if not shop["open"]:
                return a.note(self.world.life.service(cmd.place))
            if now < a.interact_after:
                return a.note("刚刚已经互动过了")
            return self.interact(r, shop, now)
        if op == "allow":
            if not r.character or r.kind != "player" or a.meeting:
                return a.note("请先登录并结束当前约见")
            stop(r)
            a.control = "waiting"
            a.intent = "等待同角色的 Python Agent 接入"
            a.place = None
            return a.note("已授权外部 Agent", True)
        if op == "say":
            if now < a.talk_after or not cmd.text:
                return a.note("请稍后再说")
            if cmd.npc:
                q = self.citizens.get("npc:" + cmd.npc)
                if (
                    not q
                    or not r.character
                    or not q.autonomous
                    or q.room != r.room
                    or math.dist(pos(r), pos(q)) > 4
                    or self.world.social.blocked(r, q)
                    or not self.world.director.policies[cmd.npc]["chat"]
                ):
                    return a.note("这位居民暂时无法交谈")
            self.say(r, cmd.text, now, cmd.npc)
            a.talk_after = now + 0.8
            return "已发送"
        if op == "emote":
            if a.route or a.meeting:
                return a.note("请先结束任务")
            stop(r)
            r.wave_until = now + 2
            return a.note("挥手打招呼")
        place = self.nav.places.get(cmd.place)
        if op == "interact":
            if a.meeting and a.meeting.coop and cmd.task != a.meeting.task:
                return a.note("请选择当前共同委托")
            if cmd.task and (not a.meeting or cmd.task != a.meeting.task):
                if a.last_award and a.last_award["task"] == cmd.task:
                    return a.note("本次约见已领取海风印章")
                return a.note("这次约见已结束")
            if not place or distance(r, place) > RANGE:
                return a.note("请靠近互动点")
            if a.meeting and (not a.meeting.ready or cmd.place != a.place):
                return a.note("等双方挥手后再互动")
            if now < a.interact_after:
                return a.note("刚刚已经互动过了")
            return self.interact(r, place, now)
        if now < a.plan_after:
            return a.note("请稍后再选目的地")
        a.plan_after = now + 0.15
        if op == "navigate":
            place = self.world.life.points.get(cmd.place)
            if cmd.npc:
                place = self.world.life.npcs.get(cmd.npc)
                if not place or place.get("indoor"):
                    return a.note("居民暂时不在街区")
            if a.meeting:
                return a.note("请先取消约见")
            if place:
                target = (
                    self.world.life.approach(cmd.npc)
                    if cmd.npc
                    else (place["x"], place["z"])
                )
            elif cmd.place or cmd.x is None or cmd.z is None:
                return a.note("请选择目的地")
            else:
                target = (cmd.x, cmd.z)
            route = self.world.housing.navigation(r).path(pos(r), target)
            if route is None:
                return a.note("这里无法通行，请换个落脚点")
            if cmd.npc and self.world.director and not r.riding:
                self.world.director.wait_for_visitor(cmd.npc, now)
            stop(r)
            a.route, a.place = route, None if cmd.npc else cmd.place
            a.intent = "前往" + (place["name"] if place else "标记点") if route else ""
            return a.note(a.intent or "已到达", remote)
        if not place:
            return a.note("请选择约见地点")
        if op == "delegate" and r.kind != "player":
            return a.note("只有玩家可委托")
        return self.meet(r, place, cmd.partner, op == "delegate", now)

    def interact(self, r, place, now):
        if place["id"] in self.world.life.shops:
            shop = self.world.life.shops[place["id"]]
            result = self.world.life.service(place["id"])
            if not shop["open"]:
                if not r.activity.meeting:
                    return r.activity.note(result)
                result = "在门廊一起吹海风"
        else:
            result = RESULT[place["kind"]]
        if r.activity.meeting:
            m = r.activity.meeting
            if m.coop:
                if any(
                    distance(self.people[uid], place) > RANGE
                    for uid in (m.host, m.guest)
                ):
                    return r.activity.note("请等队友到达")
                m.signed.add(r.uid)
                if len(m.signed) < 2:
                    r.activity.intent = "已签到，等待队友"
                    return r.activity.note(r.activity.intent)
                result = place["name"] + " · 共同委托完成 · 海风印章 +1"
            else:
                result = place["name"] + " · 赴约成功，" + result + " · 海风印章 +1"
            for uid in (m.host, m.guest):
                activity = self.people[uid].activity
                activity.interact_after = now + 2
                activity.last_award = dict(
                    task=m.task, place=m.place, created=int(time.time())
                )
                if self.people[uid].character:
                    activity.award = activity.last_award
                else:
                    activity.stamps += 1
            self.finish(r, result, keep_remote=True)
        else:
            stop(r)
            a = r.activity
            a.intent = ""
            a.interact_after = now + 2
            a.note(result, True)
        return result

    def meet(self, r, place, partner, delegate, now, coop=False):
        a = r.activity
        m = a.meeting
        if m:
            if m.coop and delegate:
                return a.note("共同委托需要本人确认")
            if (
                m.accepted
                or r.uid != m.guest
                or partner != m.host
                or place["id"] != m.place
            ):
                return a.note("请先结束上一次约见")
            m.accepted = True
            a.control = "helper" if delegate else a.control
            return self.start(m)
        guest = self.people.get(partner)
        if partner:
            if not guest or (guest.uid in self.citizens and not guest.autonomous):
                return a.note("对方已离线，请另约伙伴", True)
            if self.world.social.blocked(r, guest):
                return a.note("对方暂不可用")
            b = guest.activity
            if (
                guest is r
                or guest.room
                or guest.riding
                or b.meeting
                or b.pending
                or b.control not in ("manual", "remote")
                or b.route
                or guest.dx
                or guest.dz
            ):
                return a.note("对方正忙，请稍后再约")
        else:
            try:
                guest = self.world.join(
                    Join(type="join", kind="agent", name="小橘", id="Mochi")
                )
            except OverflowError:
                return a.note("小镇已满，暂时无法邀请小橘")
            for x in (-8.0, 8.0, -12.0, 12.0):
                if self.world.free(x, 4) and all(
                    p.room or math.dist(pos(p), (x, 4)) > 1.5
                    for p in self.people.values()
                ):
                    guest.x, guest.z = x, 4.0
                    break
        m = Meeting(
            r.uid,
            guest.uid,
            place["id"],
            now + 75,
            guide=not partner,
            accepted=not partner,
            coop=coop,
        )
        if delegate:
            a.control = "helper"
        if m.guide:
            guest.activity.control = "helper"
        stop(r)
        for p, other in ((r, guest), (guest, r)):
            b = p.activity
            b.meeting, b.place = m, m.place
            b.intent = (
                ("共同委托 · " if coop else "")
                + ("等待回应" if p is r else "收到邀请")
                + " · "
                + place["name"]
            )
            b.note(
                ("委托赴约" if b.control == "helper" else "约见")
                + " · "
                + other.profile.name
                + " · "
                + place["name"],
                True,
            )
        return self.start(m) if m.accepted else a.intent

    def start(self, m, *, restoring=False):
        place = self.nav.places[m.place]
        host = self.people[m.host]
        for uid, side in ((m.host, -1), (m.guest, 1)):
            r = self.people[uid]
            target = (place["x"] + 0.69 * side, place["z"] + 0.15)
            if any(
                not p.room
                and p.uid not in (m.host, m.guest)
                and (
                    # A passer-by crossing the reserved spot during a reconnect
                    # must not cancel the accepted meeting.
                    (not restoring and math.dist(pos(p), target) < 0.45)
                    or (
                        p.activity.meeting
                        and p.activity.meeting.accepted
                        and p.activity.place == m.place
                    )
                )
                for p in self.world.residents.values()
            ):
                self.finish(host, "入口有人停留，请稍后再约或换地点", keep_remote=True)
                return host.activity.notice
            # A busy counter can have a clerk or a separate NPC meeting. Pick
            # another standing spot within interaction range without displacing anyone.
            if not restoring:

                def clear(point):
                    return all(
                        p.room
                        or p.uid in (m.host, m.guest)
                        or (
                            math.dist(pos(p), point) >= 0.45
                            and (
                                not p.activity.route
                                or math.dist(p.activity.route[-1], point) >= 0.45
                            )
                        )
                        for p in self.people.values()
                    )

                if not clear(target):
                    target = next(
                        (
                            pt
                            for dx, dz in (
                                (0.7, 0.9),
                                (1.15, 0.4),
                                (0.35, 1.22),
                                (1.14, -0.34),
                            )
                            if self.world.free(
                                *(pt := (place["x"] + dx * side, place["z"] + dz))
                            )
                            and clear(pt)
                        ),
                        target,
                    )
            route = self.nav.path(pos(r), target)
            if route is None:
                self.finish(host, "入口被挡，请换地点或稍后再约", keep_remote=True)
                return host.activity.notice
            stop(r)
            r.activity.route = route
            r.activity.intent = "前往" + place["name"]
        return host.activity.intent

    def walk(self, r, now, dt):
        a = r.activity
        if not a.route:
            return False
        budget = dt * (6.3 if r.riding else 2.1)
        while budget > 0 and a.route:
            x, z = a.route[0]
            d = math.dist(pos(r), (x, z))
            r.facing = math.atan2(x - r.x, z - r.z)
            if d <= budget:
                r.x, r.z = a.route.pop(0)
            else:
                r.x += (x - r.x) * budget / d
                r.z += (z - r.z) * budget / d
            budget -= d
        r.motion = "Walk"
        r.y = self.world.housing.space(r).elevation(r.x, r.z)
        if not a.route:
            a.intent = "等待伙伴" if a.meeting else ""
            a.dirty = True
            a.note(
                "已到达"
                + (self.world.life.points[a.place]["name"] if a.place else "标记点"),
                a.control != "manual",
            )
        return True

    def update(self, now):
        for host in list(self.people.values()):
            if (
                host.activity.pending
                and time.time() >= host.activity.pending["expires"]
            ):
                self.finish(host, "伙伴未在时限内返回，约见已结束")
            m = host.activity.meeting
            if not m or host.uid != m.host:
                continue
            guest = self.people.get(m.guest)
            if not guest or now > m.deadline:
                self.finish(
                    host, "对方已离线" if not guest else "约见超时，可重新邀请或换地点"
                )
                continue
            if not m.accepted or host.activity.route or guest.activity.route:
                continue
            if m.wave is None:
                m.wave = now
                for r, p in ((host, guest), (guest, host)):
                    r.facing = math.atan2(p.x - r.x, p.z - r.z)
                    r.activity.intent = "与" + p.profile.name + "打招呼"
                    r.activity.dirty = True
                host.wave_until = now + 2
                self.say(host, "嗨，很高兴见到你！", now)
            elif not m.replied and now - m.wave >= 0.85:
                m.replied = True
                host.activity.dirty = guest.activity.dirty = True
                guest.wave_until = now + 2
                self.say(guest, "你来啦，一起歇会儿吧！", now)
            elif not m.ready and now - m.wave >= 3:
                m.ready = True
                for p in (host, guest):
                    p.activity.intent = "完成互动"
                    p.activity.note(
                        "已会合，请双方签到" if m.coop else "已会合，点击互动", True
                    )
                if host.activity.control == "helper" or (
                    not m.guide and guest.activity.control == "helper"
                ):
                    self.interact(host, self.nav.places[m.place], now)
