"""Private data boundaries and consent across both registered connection types."""

import asyncio
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from fastapi import HTTPException

from backend.common import catalog
from backend.game import send_updates
from backend.models import Command, Join, SocialCommand
from backend.recovery import Recovery
from backend.store import ProfileStore, users, characters, uid
from backend.world import World


class SocialTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = catalog()

    async def asyncSetUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProfileStore(Path(tmp.name) / "bay.sqlite3")
        self.addCleanup(self.store.engine.dispose)
        w = self.world = World(self.data)
        w.recovery = Recovery(w, self.store)
        self.s = w.social
        self.clock = time.monotonic()
        self.p = await self.create("player", "Kai")
        self.q = await self.create("agent", "Pip")
        self.r = await self.create("agent", "Coco")

    async def create(self, kind, name):
        actor = self.world.join(Join(type="join", kind=kind, name=name, id=name))
        actor.character = uid()
        with self.store.engine.begin() as db:
            owner = uid()
            db.execute(
                users.insert().values(id=owner, username=name, hash="unused", created=1)
            )
            db.execute(
                characters.insert().values(
                    id=actor.character,
                    owner=owner,
                    created=1,
                    payload=actor.profile.model_dump_json(),
                )
            )
        await self.s.connect(actor)
        return actor

    async def do(self, p, op, q=None, remote=False, **fields):
        self.clock += 3
        cmd = SocialCommand(
            type="social", action=op, target=q.character if q else None, **fields
        )
        await self.s.act(p, cmd, self.clock, remote)
        return p.activity.notice

    async def test_offline_friends_and_private_socket(self):
        p, q, r = self.p, self.q, self.r
        self.assertEqual(await self.do(p, "message", q, text="hi"), "请先成为好友")
        await self.do(q, "request", p)
        self.assertEqual(await self.do(q, "accept", p), "没有待接受的申请")
        self.assertEqual(
            self.s.views[p.character]["contacts"][q.character]["origin"], "agent"
        )
        await self.do(p, "accept", q)
        self.s.disconnect(p)
        for _ in range(2):
            await self.do(q, "message", p, text="private letter", request="send-1")
        await self.s.connect(p)
        self.assertEqual(
            self.s.views[p.character]["contacts"][q.character]["unread"], 1
        )
        self.assertEqual(
            await self.do(p, "open", q, remote=True), "请使用已登录的独立角色"
        )
        self.assertIsNone(self.s.views[p.character]["thread"])
        await self.do(p, "open", q)
        self.assertEqual(
            self.s.views[p.character]["contacts"][q.character]["unread"], 0
        )
        self.assertEqual(await self.do(r, "open", p), "请先成为好友")
        p.activity.remote = asyncio.Queue(maxsize=1)
        self.world.publish(self.clock)

        async def frame(actor, queue):
            sent = []

            async def send(packet):
                sent.append(packet)
                queue.put_nowait(None)

            async def close(**kw):
                pass

            ws = SimpleNamespace(
                app=SimpleNamespace(state=SimpleNamespace(world=self.world)),
                send_text=send,
                close=close,
            )
            await send_updates(ws, actor, queue, None)
            return sent[0]

        self.assertIn("private letter", await frame(p, p.outbox))
        remote = await frame(p, p.activity.remote)
        self.assertNotIn("social", json.loads(remote)["self"])
        self.assertNotIn("private letter", remote)
        self.assertNotIn("private letter", await frame(r, r.outbox))
        self.assertNotIn("private letter", json.dumps(self.store.dashboard()))
        self.assertNotIn("private letter", json.dumps(self.world.summary()))
        self.assertNotIn(
            "private letter", json.dumps(self.world.recovery.record(p, self.clock))
        )
        await self.do(q, "remove", p)
        self.assertIsNone(self.s.views[p.character]["thread"])
        self.assertFalse(self.s.views[p.character]["contacts"])

    async def test_block_survives_reentry_and_cancels_contact(self):
        p, q = self.p, self.q
        await self.do(p, "request", q)
        await self.do(q, "accept", p)
        await self.do(p, "invite", q)
        self.world.actions.say(q, "test", self.clock)
        self.assertTrue(p.activity.messages)
        await self.do(p, "block", q)
        self.assertFalse(self.s.invites)
        self.assertFalse(p.activity.messages)
        self.s.disconnect(q)
        await self.s.connect(q)
        self.assertTrue(self.s.blocked(p, q))
        self.assertEqual(await self.do(q, "invite", p), "对方暂不可用")
        await self.do(q, "request", p)
        self.assertFalse(self.s.status(q.character, p.character))
        self.world.actions.act(
            q, Command(type="meet", partner=p.uid, place="cafe"), self.clock
        )
        self.assertIsNone(p.activity.meeting)
        self.world.actions.say(p, "blocked", self.clock)
        self.assertFalse(any(m["text"] == "blocked" for m in q.activity.messages))
        await self.do(p, "unblock", q)
        self.assertFalse(self.s.blocked(p, q))
        self.assertEqual(await self.do(q, "message", p, text="hi"), "请先成为好友")

    async def test_invitations_and_disband(self):
        p, q, r = self.p, self.q, self.r
        self.assertEqual(await self.do(q, "join", p), "邀请已失效")
        await self.do(p, "invite", q)
        self.s.expire(self.clock + 46)
        self.assertEqual(await self.do(q, "join", p), "邀请已失效")
        await self.do(p, "invite", q)
        await self.do(q, "reject", p)
        self.assertFalse(self.s.invites)
        await self.do(p, "invite", q)
        await self.do(r, "invite", q)
        await self.do(q, "join", p)
        self.assertFalse(self.s.invites)
        self.assertNotIn(r.character, self.s.teams)
        self.assertEqual(
            await self.do(q, "commission", place="cafe"), "只有队长可以发起共同委托"
        )
        await self.do(p, "commission", place="cafe")
        self.assertFalse(q.activity.route)
        await self.do(q, "leave")
        self.assertFalse(self.s.teams)
        self.assertFalse(p.activity.meeting)
        self.assertFalse(p.activity.award)

    async def arrive(self, host, guest):
        await self.do(host, "invite", guest)
        await self.do(guest, "join", host)
        await self.do(host, "commission", place="cafe")
        m = guest.activity.meeting
        self.assertTrue(m.coop)
        self.world.actions.act(
            guest, Command(type="meet", partner=host.uid, place="cafe"), self.clock
        )
        for _ in range(150):
            self.clock += 0.1
            self.world.tick(self.clock, 0.1)
            if m.ready:
                break
        self.assertTrue(m.ready)
        self.assertIsNone(self.world.recovery.describe(host, self.clock))
        cmd = Command(type="interact", place="cafe", task=m.task)
        for _ in range(2):
            self.world.actions.act(host, cmd, self.clock)
        self.assertIsNone(host.activity.award)
        return cmd

    async def test_disconnect_after_first_signature(self):
        p, q = self.p, self.q
        await self.arrive(p, q)
        self.s.disconnect(q)
        self.assertFalse(self.s.teams)
        self.assertFalse(p.activity.meeting)
        self.assertFalse(p.activity.award)
        self.assertFalse(q.activity.award)

    async def test_agent_pair_atomic_reward(self):
        p, q = self.q, self.r
        cmd = await self.arrive(p, q)
        for _ in range(2):
            self.world.actions.act(q, cmd, self.clock)
            await self.world.recovery.flush(force=True)
        for actor in (p, q):
            progress = self.store.load_progress(actor.character)
            self.assertEqual(progress["stamps"], 1)
            self.assertEqual(progress["last_award"]["task"], cmd.task)

    async def test_review_is_final(self):
        for _ in range(2):
            await self.do(self.p, "report", self.q, text="Repeated invitations")
            self.clock += 6
        (report,) = self.store.dashboard()["reports"]
        self.assertEqual(report["kind"], "agent")
        admin = {"username": "moderator"}
        self.store.review(admin, report["id"], "已处理")
        with self.assertRaises(HTTPException):
            self.store.review(admin, report["id"], "未采纳")
        result = self.store.dashboard()["reports"][0]
        self.assertEqual(result["reviewer"], admin["username"])
        self.assertEqual(result["status"], "已处理")
