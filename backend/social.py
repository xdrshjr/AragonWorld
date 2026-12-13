"""Ephemeral invitations and two-seat teams, keyed by persistent character id."""

import asyncio

from . import social_store

NOTICES = {
    "request": "好友申请已发送",
    "accept": "已成为好友",
    "decline": "好友申请已结束",
    "remove": "已移除好友",
    "block": "已屏蔽，双方不能再互动",
    "unblock": "已解除屏蔽",
    "message": "私信已发送",
    "report": "举报已提交管理员",
    "open": "已打开私聊",
}


class Social:
    def __init__(self, world):
        self.world = world
        self.online = {}
        self.views = {}
        self.hidden = {}
        self.invites = {}
        self.teams = {}
        self.cooldowns = {}

    async def connect(self, actor):
        key = actor.character
        view, hidden = await asyncio.to_thread(
            social_store.load, self.world.recovery.store.engine, key
        )
        self.online[key] = actor
        self.views[key] = view
        self.hidden[key] = hidden
        self.refresh(key)

    def blocked(self, left, right):
        a, b = left.character, right.character
        if not a or not b:
            return False
        return (
            b in self.hidden.get(a, ())
            or a in self.hidden.get(b, ())
            or self.status(a, b) == "blocked"
            or self.status(b, a) == "blocked"
        )

    def status(self, me, peer):
        return self.views.get(me, {}).get("contacts", {}).get(peer, {}).get("status")

    def refresh(self, key):
        if key not in self.online:
            return
        # Copy-on-write so each socket can detect changes even after dropped frames.
        self.views[key] = {
            **self.views[key],
            "invites": [a for a, (b, _) in self.invites.items() if b == key],
            "sent": self.invites[key][0] if key in self.invites else None,
            "team": self.teams.get(key),
        }

    def withdraw(self, host, reason=""):
        peer, _ = self.invites.pop(host)
        self.refresh(host)
        self.refresh(peer)
        if reason:
            for key in (host, peer):
                self.online[key].activity.note(reason)

    def expire(self, now):
        for host, (_, end) in list(self.invites.items()):
            if now >= end:
                self.withdraw(host, "组队邀请已过期")

    def leave(self, key, reason):
        team = self.teams.get(key)
        if not team:
            return
        a = self.online[key].activity
        if a.meeting and a.meeting.coop:
            self.world.actions.finish(self.online[key], reason + "，共同委托取消")
        for member in team:
            self.teams.pop(member)
            self.refresh(member)
            self.online[member].activity.note(reason)

    def disconnect(self, actor):
        key = actor.character
        if key not in self.online:
            return
        self.leave(key, "队友离线，小队已解散")
        for host, (peer, _) in list(self.invites.items()):
            if key in (host, peer):
                self.withdraw(host, "对方离线，组队邀请已失效")
        for table in (self.online, self.views, self.hidden, self.cooldowns):
            table.pop(key, None)

    def cut(self, me, peer):
        for host, other in ((me, peer), (peer, me)):
            if self.invites.get(host, (None,))[0] == other:
                self.withdraw(host, "组队邀请已撤回")
        if peer in self.teams.get(me, ()):
            self.leave(me, "小队已解散")
        for key, other in ((me, peer), (peer, me)):
            actor = self.online.get(key)
            if not actor:
                continue
            a = actor.activity
            if a.pending and a.pending["partner"] == other:
                self.world.actions.finish(actor, "约见已结束")
            partner = self.online.get(other)
            if partner:
                if a.meeting and partner.uid in (a.meeting.host, a.meeting.guest):
                    self.world.actions.finish(actor, "约见已结束")
            a.messages = [m for m in a.messages if m.get("character") != other]

    def squad(self, actor, cmd, now):
        op, me, peer = cmd.action, actor.character, cmd.target
        self.expire(now)
        team = self.teams.get(me)
        if op == "leave":
            if not team:
                return "当前没有小队"
            self.leave(me, "队友退出，小队已解散")
            return "已退出小队"
        if op == "commission":
            if not team or team[0] != me:
                return "只有队长可以发起共同委托"
            peer = team[1]
            place = self.world.actions.nav.places.get(cmd.place)
            if not place:
                return "请选择会合地点"
        other = self.online.get(peer)
        if not other or other is actor or self.blocked(actor, other):
            return "对方暂不可用"
        if op == "reject":
            for host, target in ((me, peer), (peer, me)):
                if self.invites.get(host, (None,))[0] == target:
                    self.withdraw(host, "组队邀请已结束")
                    return "组队邀请已结束"
            return "邀请已失效"
        for p in (actor, other):
            a = p.activity
            if (
                p.room
                or p.riding
                or a.meeting
                or a.pending
                or a.route
                or a.control != "manual"
                or p.dx
                or p.dz
            ):
                return "请等双方空闲后再试"
        if op == "commission":
            return self.world.actions.meet(
                actor, place, other.uid, False, now, coop=True
            )
        if team or peer in self.teams:
            return "已有小队，请先退出"
        if op == "invite":
            if self.invites.get(peer, (None,))[0] == me:
                return "已收到对方邀请，请选择加入或婉拒"
            if me in self.invites:
                return "已有邀请，请先撤回"
            self.invites[me] = (peer, now + 45)
            self.refresh(me)
            self.refresh(peer)
            other.activity.note("收到组队邀请，打开社交查看")
            return "已邀请，等待对方确认"
        if self.invites.get(peer, (None,))[0] != me:
            return "邀请已失效"
        for host, (target, _) in list(self.invites.items()):
            if host in (me, peer) or target in (me, peer):
                self.withdraw(host, "组队邀请已结束")
        self.teams[me] = self.teams[peer] = [peer, me]
        self.refresh(me)
        self.refresh(peer)
        other.activity.note("小队已成立，可发起共同委托")
        return "已加入小队"

    async def act(self, actor, cmd, now, remote=False):
        a = actor.activity
        if cmd.request and cmd.request in a.receipts:
            return
        if remote or not actor.character:
            result = "请使用已登录的独立角色"
        else:
            result = await self.perform(actor, cmd, now)
        if cmd.action not in ("open", "close") or result not in (
            "已打开私聊",
            "已关闭私聊",
        ):
            a.note(result)
        a.receipt(cmd.request, result)

    async def perform(self, actor, cmd, now):
        me, peer, op = actor.character, cmd.target, cmd.action
        limits = self.cooldowns.setdefault(me, {})
        reading = (
            op == "open"
            and (self.views[me]["thread"] or {}).get("peer") == peer
            and self.views[me]["contacts"].get(peer, {}).get("unread")
        )
        if not reading and now < limits.get(op, 0):
            return "操作频繁，请稍后再试"
        limits[op] = now + {"request": 2, "invite": 2, "message": 0.6, "report": 5}.get(
            op, 0.15
        )
        if op in ("invite", "join", "reject", "leave", "commission"):
            return self.squad(actor, cmd, now)
        if op == "close":
            self.views[me] = {**self.views[me], "thread": None}
            return "已关闭私聊"
        other = self.online.get(peer)
        status = self.status(me, peer)
        if not peer or me == peer or (not other and not status):
            return "请选择在线角色或已有联系人"
        if op in ("message", "report") and not cmd.text:
            return "请输入内容"
        if op == "request" and (status or peer in self.hidden[me]):
            return "暂时无法申请好友"
        if op == "accept" and status != "incoming":
            return "没有待接受的申请"
        if op == "decline" and status not in ("incoming", "outgoing"):
            return "申请已结束"
        if op in ("remove", "message", "open") and status != "friend":
            return "请先成为好友"
        if (op == "block" and status == "blocked") or (
            op == "unblock" and status != "blocked"
        ):
            return "屏蔽状态未变化"
        if op == "request" and any(
            len(self.views[key]["contacts"]) >= 100 for key in (me, peer)
        ):
            return "联系人已满，请先整理申请"
        keys = [me, peer] if other and op not in ("open", "report") else [me]
        threads = {key: (self.views[key]["thread"] or {}).get("peer") for key in keys}
        if op == "open":
            threads[me] = peer
        kind = "offline"
        if other:
            kind = (
                other.kind
                if other.activity.control == "manual"
                else other.activity.control
            )
        views = await asyncio.to_thread(
            social_store.change,
            self.world.recovery.store.engine,
            actor,
            cmd,
            kind,
            threads,
        )
        if views is None:
            return "已提交过举报，请等待审核"
        for key, (view, hidden) in views.items():
            self.views[key], self.hidden[key] = view, hidden
            self.refresh(key)
        if op == "block":
            self.cut(me, peer)
        if other and op in ("request", "accept"):
            other.activity.note("收到好友申请" if op == "request" else "好友申请已通过")
        return NOTICES[op]
