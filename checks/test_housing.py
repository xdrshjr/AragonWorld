"""Room isolation, durable edits and server-authoritative transport."""

import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from pydantic import ValidationError

from backend.activities import pos
from backend.common import catalog
from backend.game import send_updates
from backend.housing import DOOR, DEFAULT
from backend.models import Command, HomeCommand, Input, Join, SocialCommand
from backend.recovery import Recovery
from backend.store import ProfileStore, users, characters, uid
from backend.world import World


class HousingTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "bay.sqlite3"
        self.store = ProfileStore(self.path)
        self.addCleanup(self.store.engine.dispose)
        self.w = World(catalog())
        self.w.recovery = Recovery(self.w, self.store)
        self.h = self.w.housing
        self.now = time.monotonic()
        self.p = await self.create("Kai")
        self.q = await self.create("Pip", "agent")

    async def create(self, name, kind="player"):
        actor = self.w.join(Join(type="join", kind=kind, name=name, id=name))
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
        await self.w.social.connect(actor)
        actor.x, actor.z = DOOR
        return actor

    async def command(self, p, op, other=None, remote=False, **values):
        self.now += 3
        cmd = HomeCommand(
            type="home", action=op, target=other.character if other else None, **values
        )
        await self.h.act(p, cmd, self.now, remote)
        return p.activity.notice

    async def social(self, p, op, other):
        self.now += 3
        await self.w.social.act(
            p, SocialCommand(type="social", action=op, target=other.character), self.now
        )

    async def friends(self, guest):
        await self.social(self.p, "request", guest)
        await self.social(guest, "accept", self.p)

    async def test_invitation_and_access_loss(self):
        p, q = self.p, self.q
        await self.command(p, "enter", remote=True)
        self.assertIsNone(p.room)
        await self.command(p, "enter")
        await self.command(p, "invite", q)
        self.assertFalse(self.h.invites)
        await self.friends(q)
        await self.command(q, "enter", p)
        self.assertIsNone(q.room)
        await self.command(p, "invite", q)
        q.x = 0
        self.assertIn("入口", await self.command(q, "enter", p))
        q.x, q.z = DOOR
        self.now += 91
        self.assertIn("有效邀请", await self.command(q, "enter", p))
        for actor, other in [(q, p), (p, q)]:
            await self.command(p, "invite", q)
            await self.command(actor, "dismiss", other)
            self.assertFalse(self.h.invites)
        await self.command(p, "invite", q)
        await self.command(q, "enter", p)
        self.assertEqual(q.room, p.character)
        self.assertIn(
            "只有屋主", await self.command(q, "stow", item="sofa", revision=0)
        )
        await self.social(p, "block", q)
        self.h.tick(self.now)
        self.assertIsNone(q.room)
        self.assertEqual(pos(q), DOOR)

    async def test_capacity_and_owner_disconnect(self):
        p = self.p
        group = [self.q] + [await self.create(name) for name in ("Leo", "Mia", "Coco")]
        await self.command(p, "enter")
        for actor in group:
            await self.friends(actor)
            await self.command(p, "invite", actor)
        self.assertIn("四位", p.activity.notice)
        self.assertEqual(len(self.h.invites), 3)
        for actor in group[:2]:
            await self.command(actor, "enter", p)
            self.assertEqual(actor.room, p.character)
        self.assertEqual(len({pos(actor) for actor in [p, *group[:2]]}), 3)
        self.h.disconnect(p)
        self.assertFalse(self.h.invites)
        self.assertFalse(self.h.rooms)
        for actor in group:
            self.assertIsNone(actor.room)
            self.assertEqual(pos(actor), DOOR)

    async def test_snapshot_and_chat_isolation(self):
        p, q = self.p, self.q
        await self.command(p, "enter")
        q.x, q.z = pos(p)
        self.w.actions.say(p, "private", self.now)
        self.assertFalse(q.activity.messages)
        self.w.publish(self.now)
        await self.command(p, "exit")

        async def frame(actor):
            sent = []

            async def send(packet):
                sent.append(json.loads(packet))
                actor.outbox.put_nowait(None)

            async def close(**kw):
                pass

            await send_updates(
                SimpleNamespace(send_text=send, close=close), actor, actor.outbox, None
            )
            return sent[0]

        inside, outside = await frame(p), await frame(q)
        self.assertEqual(inside["self"]["home"]["layout"], DEFAULT)
        self.assertIsNone(outside["self"]["home"]["layout"])
        hidden = next(a for a in outside["residents"] if a["uid"] == p.uid)
        self.assertTrue(hidden["hidden"])
        self.assertEqual((hidden["x"], hidden["z"]), DOOR)
        self.assertNotIn("private", json.dumps(outside))
        self.assertFalse(p.activity.messages)

    async def test_layout_validation_and_persistence(self):
        p = self.p
        await self.command(p, "enter")
        with self.assertRaises(ValidationError):
            HomeCommand(type="home", action="move", item="pouf", x=0.2, z=1)
        for x, z, reason in [(4.5, 0, "墙壁"), (0, 3, "地垫"), (-1, -0.5, "已有家具")]:
            self.assertIn(
                reason, await self.command(p, "move", item="pouf", revision=0, x=x, z=z)
            )
        p.x, p.z = 1.5, 1.5
        self.assertIn(
            "有人", await self.command(p, "move", item="pouf", revision=0, x=1.5, z=1.5)
        )
        p.x, p.z = 0, 3
        self.assertIsNone(self.h.navigation(p).path(pos(p), (1, 0.5)))
        self.w.actions.command(
            p, Command(type="navigate", x=-2.5, z=-1.5), self.now, False
        )
        self.assertTrue(p.activity.route)
        self.assertIn(
            "已保存",
            await self.command(
                p, "move", item="pouf", revision=0, x=1.5, z=1.5, turn=1
            ),
        )
        self.assertFalse(p.activity.route)
        self.assertIn("已更新", await self.command(p, "stow", item="desk", revision=0))
        await self.command(p, "stow", item="desk", revision=1, request="remove")
        await self.command(p, "stow", item="bed", revision=2, request="remove")
        self.assertFalse(self.store.save_home(p.character, 0, {}))
        self.assertFalse(self.store.save_home(p.character, 1, {}))
        self.h.disconnect(p)
        reopened = ProfileStore(self.path)
        self.addCleanup(reopened.engine.dispose)
        rev, layout = reopened.load_home(p.character)
        self.assertEqual(rev, 2)
        self.assertIn("bed", layout)
        self.assertNotIn("desk", layout)
        self.assertEqual(layout["pouf"], [1.5, 1.5, 1])
        self.assertEqual(reopened.load_home(self.q.character), (0, None))

    async def test_board_and_furniture_collision(self):
        p = self.p
        p.x, p.z = 29.5, 0
        self.assertIn("太窄", await self.command(p, "ride"))
        p.x, p.z = 0, 0
        await self.command(p, "ride")
        self.assertTrue(p.riding)
        p.accept(Input(type="input", x=1), self.now)
        p.advance(self.now, 0.1, self.h.space(p))
        self.assertAlmostEqual(p.x, 0.63)
        p.x = 29.3
        p.advance(self.now, 0.1, self.h.space(p))
        self.assertEqual(p.x, 29.3)
        await self.command(p, "park")
        self.assertFalse(p.riding)
        p.x = 0
        await self.command(p, "ride")
        await self.command(p, "go")
        self.assertTrue(p.activity.route)
        self.assertIsNone(self.w.recovery.record(p, self.now)["state"]["goal"])
        for _ in range(120):
            if not self.w.actions.walk(p, self.now, 0.1):
                break
            self.assertTrue(self.h.lanes.free(*pos(p)))
        self.assertEqual(pos(p), DOOR)
        await self.command(p, "enter")
        self.assertFalse(p.riding)
        self.assertEqual(p.room, p.character)
        row = self.w.recovery.record(p, self.now)
        self.assertEqual((row["x"], row["z"]), DOOR)
        p.x, p.z = 1, 1.4
        p.accept(Input(type="input", z=-1, run=True), self.now)
        p.advance(self.now, 0.1, self.h.space(p))
        self.assertEqual(p.z, 1.4)
