"""No credentials or network required. All actors are in a temporary world."""

import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from backend import agency_store as db, ledger
from backend.autonomy import Decision, infer
from backend.common import catalog
from backend.director import Director
from backend.models import Profile, Command, Input, EconomyCommand
from backend.recovery import Recovery
from backend.store import ProfileStore, users, characters, wallets, uid
from backend.world import World


def seed(store, world, count):
    keys = []
    presets = list(world.presets)
    for idx in range(count):
        key = uid()
        keys.append(key)
        preset = presets[idx % len(presets)]
        profile = Profile(
            id=preset, name="岛民" + str(idx), style=world.presets[preset]
        )
        with store.engine.begin() as c:
            owner = uid()
            c.execute(
                users.insert().values(
                    id=owner, username="island" + owner[:16], hash="unused", created=1
                )
            )
            c.execute(
                characters.insert().values(
                    id=key, owner=owner, payload=profile.model_dump_json(), created=1
                )
            )
            c.execute(
                wallets.insert().values(
                    character=key, coins=20, day=int(time.time() // ledger.DAY)
                )
            )
        db.save_policy(store.engine, key, db.Policy(enabled=True))
    return keys


class AutonomyTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProfileStore(Path(tmp.name) / "world.sqlite3")
        self.engine = self.store.engine
        self.addCleanup(self.engine.dispose)
        self.w = World(catalog())
        self.w.recovery = Recovery(self.w, self.store)
        self.keys = seed(self.store, self.w, 2)
        self.d = self.w.director = Director(self.w)
        await self.d.start()
        self.p, self.q = [self.w.social.online[k] for k in self.keys]
        self.now = time.monotonic() + 8

    async def test_takeover_and_grace(self):
        p, q = self.p, self.q
        key = p.character
        self.assertEqual(len(self.d.locals), 6)
        self.assertEqual(len(self.w.residents), 2)
        await self.d.reconnect(
            dict(
                id=key,
                session="first",
                kind="player",
                payload=p.profile.model_dump_json(),
            )
        )
        with self.assertRaises(ValueError):
            await self.d.reconnect(dict(id=key, session="other", kind="player"))
        future = asyncio.create_task(asyncio.sleep(10))
        self.d.minds[key].pending = future
        for _ in range(500):
            self.assertTrue(self.d.drive(p, Input(type="input", x=1), False))
            self.assertFalse(p.autonomous)
            self.assertTrue(q.autonomous)
            self.d.drive(p, Command(type="handoff"), False)
            self.assertTrue(p.autonomous)
        await asyncio.sleep(0)
        self.assertTrue(future.cancelled())
        self.assertEqual(p.epoch, 1001)
        self.d.drive(p, Command(type="takeover"), False)
        await self.d.detach(p, False)
        self.assertAlmostEqual(p.grace - time.time(), 60, delta=2)
        await self.d.sync()
        self.assertFalse(p.autonomous)
        p.grace = time.time() - 1
        await self.d.sync()
        self.assertTrue(p.autonomous)
        await self.d.reconnect(
            dict(
                id=key,
                session="second",
                kind="player",
                payload=p.profile.model_dump_json(),
            )
        )
        self.d.drive(p, Command(type="takeover"), False)
        await self.d.detach(p, True)
        self.assertTrue(p.autonomous)
        self.assertEqual(len(self.w.residents), 2)

    async def test_memory_scopes_restart_and_edit(self):
        p, q = self.p, self.q
        for v in ["private", "public", "shared", "personal"]:
            self.d.remember(p, "test", v, q.character, v)
        await self.d.flush()

        def recall(channel, peer=q.character):
            return " ".join(db.recall(self.engine, p.character, "", peer, channel)[0])

        self.assertIn("public", recall("public"))
        self.assertNotIn("shared", recall("public"))
        self.assertNotIn("private", recall("direct"))
        self.assertIn("shared", recall("direct"))
        self.assertNotIn("shared", recall("direct", "Kai"))
        self.assertNotIn("personal", recall("direct"))
        for _ in range(52):
            self.d.bond(p, q, "相遇")
        await self.d.flush()
        self.assertTrue(
            any(
                "personal" in v
                for v in db.recall(
                    self.engine, p.character, "personal", q.character, "direct"
                )[0]
            )
        )
        self.assertNotIn("personal", recall("direct", "Kai"))
        row = db.report(self.engine, p.character, "memories", "private")[0]
        with self.assertRaises(HTTPException):
            db.edit(self.engine, q.character, row["id"], None)
        db.edit(
            self.engine,
            p.character,
            row["id"],
            db.Edit(text="星星", visibility="private", pinned=True),
        )
        self.assertIn("星星", recall("private"))
        self.assertNotIn("星星", recall("public"))
        db.edit(self.engine, p.character, row["id"], None)
        self.assertNotIn("星星", recall("private"))
        next_world = World(catalog())
        next_world.recovery = Recovery(next_world, self.store)
        d = next_world.director = Director(next_world)
        await d.start()
        self.assertEqual(len(d.actors()), 8)
        self.assertEqual(d.minds[p.character].bonds[q.character]["count"], 52)

    async def test_cost_and_policy(self):
        p = self.p
        key = p.character

        def buy(request):
            cmd = EconomyCommand(
                type="economy", action="buy", item="card", request=request
            )
            return ledger.transact(
                self.engine, key, "auto", cmd, ["post"], [], time.time()
            )[:2]

        self.assertFalse(buy(uid())[0])
        db.save_policy(
            self.engine, key, db.Policy(enabled=True, buy=True, daily=4, reserve=18)
        )
        self.assertIn("保留", buy(uid())[1])
        db.save_policy(
            self.engine, key, db.Policy(enabled=True, buy=True, daily=4, reserve=5)
        )
        first = uid()
        self.assertTrue(buy(first)[0])
        self.assertTrue(buy(first)[0])
        self.assertIn("预算", buy(uid())[1])
        self.assertEqual(db.report(self.engine, key, "agent")["spent"], 3)
        db.control(self.engine, {"username": "operator"}, db.Options(paused=[key]))
        await self.d.sync()
        self.assertNotIn(key, self.w.social.online)
        self.assertTrue(self.q.autonomous)
        db.control(self.engine, {"username": "operator"}, db.Options())
        await self.d.sync()
        self.assertTrue(self.w.social.online[key].autonomous)
        db.save_policy(self.engine, key, db.Policy(enabled=False))
        await self.d.sync()
        self.assertNotIn(key, self.w.social.online)

    async def test_planning_and_model_failover(self):
        k = self.p.character
        db.control(
            self.engine,
            {"username": "operator"},
            db.Options(
                models=True, hourly=2, inputPrice=1.0, outputPrice=1.0, dayCost=1.0
            ),
        )
        self.w.brain.key = "test-only"
        await self.d.sync()

        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "choices": [
                        {
                            "message": {
                                "content": '{"action":"visit","goal":"去邮局","reason":"想寄信","target":"post"}'
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 35, "completion_tokens": 5},
                }

        with patch("backend.autonomy.httpx.AsyncClient.post", return_value=Response()):
            await self.d.think(self.p, self.now)
            await self.d.minds[k].pending
            await self.d.think(self.p, self.now + 1)
        self.assertTrue(self.p.activity.route)
        self.assertEqual(self.d.minds[k].goal["target"], "post")
        with patch("backend.autonomy.httpx.AsyncClient.post", side_effect=TimeoutError):
            self.assertIsNone(await infer(self.engine, "test-only", k, {}, False))
        self.assertIsNone(db.reserve(self.engine, k, 12))
        stats = db.metrics(self.engine)
        self.assertEqual((stats["calls"], stats["failed"], stats["tokens"]), (2, 1, 40))
        self.w.brain.key = ""
        await self.d.think(self.q, self.now + 20)
        self.assertTrue(
            self.q.activity.route
            or self.d.minds[self.q.character].due > self.now + 20
            or self.q.activity.meeting
        )

    async def test_conversation_and_work(self):
        p, q = self.p, self.q
        p.x, p.z = 0, 0
        q.x, q.z = 1, 0
        m = self.d.minds[p.character]
        m.step = Decision(
            action="chat", goal="聊天", reason="打招呼", target=q.character
        )
        await self.d.think(p, self.now)
        await self.d.think(q, self.now + 6)
        self.assertEqual(len(p.activity.messages), 2)
        self.assertEqual(self.d.minds[q.character].bonds[p.character]["count"], 2)
        db.save_policy(self.engine, p.character, db.Policy(enabled=True, work=True))
        await self.d.sync()
        m.step = Decision(action="work", goal="送件", reason="想帮忙", item="mail")
        for i in range(700):
            t = self.now + 8 + i / 10
            self.w.actions.walk(p, t, 0.1)
            if not p.activity.route:
                await self.d.think(p, t)
            if not m.step:
                break
        self.assertEqual(self.w.economy.views[p.character]["coins"], 32)
        self.assertIsNone(self.w.economy.views[p.character]["job"])

    async def test_authorized_trade_visit_and_revocation(self):
        from backend.housing import DOOR

        p, q = self.p, self.q
        policy = db.Policy(
            enabled=True,
            friends=True,
            trade=True,
            visit=True,
            buy=True,
            reserve=5,
            daily=10,
        )
        for k in self.keys:
            db.save_policy(self.engine, k, policy)
        await self.d.sync()
        await self.d.social(p, "request", q.character)
        await self.d.social(q, "accept", p.character)
        self.assertEqual(self.w.social.status(p.character, q.character), "friend")
        post = self.w.life.points["post"]
        p.x = q.x = post["x"]
        p.z = q.z = post["z"]
        self.assertTrue((await self.d.order(p, "buy", item="card"))[0])
        self.assertTrue(
            (await self.d.order(p, "offer", item="card", price=4, target=q.character))[
                0
            ]
        )
        ref = self.w.economy.offers[q.character]["id"]
        db.save_policy(self.engine, p.character, db.Policy(enabled=True))
        self.assertFalse((await self.d.order(q, "accept", ref=ref))[0])
        self.assertEqual(db.report(self.engine, q.character, "agent")["spent"], 0)
        db.save_policy(self.engine, p.character, policy)
        self.assertTrue((await self.d.order(q, "accept", ref=ref))[0])
        self.assertEqual(self.w.economy.views[p.character]["coins"], 21)
        self.assertEqual(self.w.economy.views[q.character]["bag"], {"card": 1})
        self.assertEqual(db.report(self.engine, q.character, "agent")["spent"], 4)
        p.x, p.z = q.x, q.z = DOOR
        for actor, action, target in ((p, "invite", q.character), (q, "join", "")):
            m = self.d.minds[actor.character]
            m.step = Decision(action=action, goal="见面", reason="聚会", target=target)
            await self.d.think(actor, self.now)
        self.assertEqual(q.room, p.character)
        self.assertEqual(p.room, p.character)
        self.d.switch(p, False, "亲自接管")
        self.assertTrue(q.autonomous)

    async def test_capacity_and_per_character_pause(self):
        seed(self.store, self.w, 22)
        with self.assertRaises(HTTPException) as limit:
            db.save_policy(self.engine, uid(), db.Policy(enabled=True))
        self.assertEqual(limit.exception.status_code, 409)
        await self.d.sync()
        self.assertEqual(len(self.w.residents), 24)
        before = self.q.epoch
        db.control(
            self.engine, {"username": "ops"}, db.Options(paused=[self.p.character])
        )
        await self.d.sync()
        self.assertEqual(self.q.epoch, before)
        self.assertTrue(self.q.autonomous)
        self.assertNotIn(self.p.character, self.w.social.online)
        db.control(self.engine, {"username": "ops"}, db.Options(stopped=True))
        await self.d.sync()
        self.assertFalse(self.w.residents)
        self.assertFalse(any(p.autonomous for p in self.d.locals.values()))
