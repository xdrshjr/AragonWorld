"""Durable game state. Stored identifiers refer to characters, never sockets."""

import asyncio
import logging
import math
import time

from sqlalchemy.exc import SQLAlchemyError

from .activities import Meeting, pos, stop
from .models import Join
from .housing import DOOR


class Recovery:
    def __init__(self, world, store):
        self.world = world
        self.store = store
        self.saved = {}
        self.retry = {}
        self.next_save = 0

    def describe(self, actor, now):
        a = actor.activity
        m = a.meeting
        if not m:
            return a.pending
        if m.coop:
            return None
        other = self.world.actions.people[m.guest if m.host == actor.uid else m.host]
        if other.uid in self.world.actions.citizens or (
            not m.guide and not other.character
        ):
            return None
        return dict(
            task=m.task,
            place=m.place,
            host=m.host == actor.uid,
            partner=other.character,
            guide=pos(other) if m.guide else None,
            accepted=m.accepted,
            helper=a.control == "helper",
            remaining=round(max(0, m.deadline - now), 2),
            wave=None if m.wave is None else round(min(3, now - m.wave), 2),
            replied=m.replied,
            ready=m.ready,
        )

    def record(self, actor, now):
        a = actor.activity
        state = dict(
            yaw=actor.facing,
            memory=dict(a.memory),
            meeting=self.describe(actor, now),
            goal=a.route[-1]
            if a.route
            and not actor.room
            and not actor.riding
            and not a.meeting
            and not a.mission
            else None,
            place=a.place,
            receipts=dict(a.receipts),
            last_award=a.last_award,
            cooldown=round(time.time() + a.interact_after - now, 2)
            if a.interact_after > now
            else 0,
        )
        return dict(
            x=DOOR[0] if actor.room else actor.x,
            z=DOOR[1] if actor.room else actor.z,
            history=a.history,
            state=state,
            award=a.award,
            events=list(a.events),
        )

    async def flush(self, force=False):
        """The world lock serializes this transaction with admissions and input."""
        now = time.monotonic()
        players = [p for p in self.world.residents.values() if p.character]
        if (
            not force
            and not self.retry
            and now < self.next_save
            and not any(p.activity.dirty for p in players)
        ):
            return True
        batch = self.retry.copy()
        for p in players:
            row = self.record(p, now)
            if row != self.saved.get(p.character):
                batch[p.character] = row
        self.next_save = now + 0.5
        if batch:
            try:
                balances = await asyncio.to_thread(self.store.save_progress, batch)
            except SQLAlchemyError:
                logging.exception("Progress write failed, retrying before publishing")
                self.retry = batch
                return False
            self.retry.clear()
            for p in players:
                if p.character in batch:
                    row = batch[p.character]
                    p.activity.events.clear()
                    row["events"] = []
                    if p.character in balances:
                        p.activity.stamps = balances[p.character]
                        p.activity.award = None
                        row["award"] = None
                    self.saved[p.character] = row
        for p in players:
            p.activity.dirty = False
        return True

    def pause(self, p):
        """Detach ephemeral connections. Only registered partners can resume."""
        a = p.activity
        m = a.meeting
        if m and not m.guide:
            other = self.world.actions.people[m.guest if m.host == p.uid else m.host]
            if (
                other.uid in self.world.actions.citizens
                or not p.character
                or not other.character
            ):
                self.world.actions.disconnect(p)
                return
            for member in (p, other):
                b = member.activity
                b.pending = self.describe(member, time.monotonic())
                b.pending["expires"] = time.time() + 75
                b.meeting = None
                b.intent = "等待伙伴重新连接"
                stop(member)
                b.note(p.profile.name + " 已离线，暂时保留约见", True)
        elif a.meeting or a.route or a.control != "manual":
            a.note("角色离线，已保存进度", True)
        if a.remote is not None:
            if a.remote.full():
                a.remote.get_nowait()
            a.remote.put_nowait(None)
            a.remote = None

    def remove(self, p):
        m = p.activity.meeting
        if m and m.guide:
            self.world.residents.pop(m.guest, None)
        self.saved.pop(p.character, None)
        self.world.residents.pop(p.uid, None)

    def restore(self, p, data):
        a = p.activity
        w = self.world
        now = time.monotonic()
        a.history = data["history"]
        a.memory = data.get("memory", {})
        a.stamps = data["stamps"]
        a.receipts = data.get("receipts", {})
        a.last_award = data.get("last_award")
        a.interact_after = now + max(0, data.get("cooldown", 0) - time.time())
        if data["x"] is not None and w.free(data["x"], data["z"]):
            p.x, p.z = data["x"], data["z"]
            p.y = w.elevation(p.x, p.z)
            p.facing = data.get("yaw", 0)
        spec = data.get("meeting")
        if not spec:
            if data.get("goal"):
                route = w.actions.nav.path(pos(p), tuple(data["goal"]))
                if route is None:
                    a.note("原路线无法通行，请重新选择目的地", True)
                elif route:
                    a.place = data["place"] if data["place"] in w.life.points else None
                    a.route = route
                    a.intent = "前往" + (
                        w.life.points[a.place]["name"] if a.place else "标记点"
                    )
                    a.note("已恢复路线", True)
            return
        if (
            spec["place"] not in w.actions.nav.places
            or spec.get("partner") in w.social.hidden.get(p.character, ())
            or w.social.status(p.character, spec.get("partner")) == "blocked"
            or spec.get("expires", math.inf) <= time.time()
        ):
            a.note("原约见已到期或地点不可用", True)
            return
        a.place = spec["place"]
        a.control = "helper" if spec["helper"] else "manual"
        if spec["guide"]:
            other = w.join(Join(type="join", kind="agent", name="小橘", id="Mochi"))
            if w.free(*spec["guide"]):
                other.x, other.z = spec["guide"]
            other.activity.control = "helper"
        else:
            other = next(
                (r for r in w.residents.values() if r.character == spec["partner"]),
                None,
            )
            if not other:
                a.pending = spec
                a.pending.setdefault("expires", time.time() + 75)
                a.intent = "等待伙伴重新连接"
                a.note("原约见已保留，可等待伙伴或取消", True)
                return
            pending = other.activity.pending
            if (
                not pending
                or pending["task"] != spec["task"]
                or pending["partner"] != p.character
                or pending["expires"] <= time.time()
            ):
                w.actions.finish(p, "原约见已结束，请重新邀请")
                return
            other.activity.pending = None
        host, guest = (p, other) if spec["host"] else (other, p)
        m = Meeting(
            host.uid,
            guest.uid,
            a.place,
            now + spec["remaining"],
            guide=bool(spec["guide"]),
            accepted=spec["accepted"],
            task=spec["task"],
        )
        for member in (host, guest):
            b = member.activity
            b.meeting = m
            b.place = m.place
            b.intent = "等待回应" if member is host else "收到邀请"
            b.note("已恢复约见 · " + w.actions.nav.places[m.place]["name"], True)
        if not m.accepted:
            return
        w.actions.start(m, restoring=True)
        if (
            not host.activity.meeting
            or spec["wave"] is None
            or host.activity.route
            or guest.activity.route
        ):
            return
        m.wave = now - spec["wave"]
        m.replied, m.ready = spec["replied"], spec["ready"]
        for member, partner in ((host, guest), (guest, host)):
            member.facing = math.atan2(partner.x - member.x, partner.z - member.z)
            member.activity.intent = (
                "完成互动" if m.ready else "与" + partner.profile.name + "打招呼"
            )
        host.wave_until = m.wave + 2
        if m.replied:
            guest.wave_until = m.wave + 2.85
