import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import agency_store as db, npcs
from backend.autonomy import Decision
from backend.common import catalog
from backend.director import Director
from backend.recovery import Recovery
from backend.store import ProfileStore
from backend.world import World
from backend.housing import DOOR
from backend.ledger import SHIFTS
from checks.agent_soak import simulate_model


class CitizenTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = ProfileStore(Path(temp.name) / "npc.db")
        self.engine = self.store.engine
        self.addCleanup(self.engine.dispose)
        self.admin = {"username": "operator"}
        await self.boot()

    async def boot(self):
        self.w = World(catalog())
        self.w.recovery = Recovery(self.w, self.store)
        self.d = self.w.director = Director(self.w)
        await self.d.start()
        self.t = time.monotonic() + 10

    def control(self, action, *keys, **changes):
        npcs.update(
            self.engine,
            self.admin,
            npcs.Control(ids=list(keys), action=action, changes=changes),
        )

    def plan(self, k, action, target="", item=""):
        m = self.d.minds[k]
        m.step = Decision(
            action=action, goal="测试目标", reason="测试理由", target=target, item=item
        )
        m.due = 0
        return m

    async def test_six_jobs_no_players_restart(self):
        self.assertEqual(len(self.w.residents), 0)
        self.assertEqual(len(self.w.social.online), 6)
        self.assertEqual(self.store.dashboard()["accounts"], [])
        for k, role in npcs.ROLES.items():
            self.plan(k, "work", item=role)
        for i in range(700):
            now = self.t + i / 10
            self.w.tick(now, 0.1)
            for k, p in self.d.locals.items():
                if self.d.minds[k].step:
                    await self.d.think(p, now)
        await self.d.flush()
        for k, role in npcs.ROLES.items():
            info = npcs.overview(self.engine, self.w.summary(), k)
            self.assertEqual(info["runtime"]["coins"], SHIFTS[role]["pay"], k)
            self.assertTrue(info["history"][0]["ok"])
        self.plan("Kai", "work", item="clerk")
        await self.d.think(self.d.locals["Kai"], self.t + 100)
        await self.d.close()
        await self.boot()
        self.assertTrue(self.w.economy.views["Kai"]["job"])
        self.assertEqual(self.w.economy.views["Mia"]["coins"], 12)

    async def test_crossing_pause_resume_and_permissions(self):
        for gap in (3.62, 7.0):
            for k, other, x in (("Coco", "Kai", 0), ("Kai", "Coco", gap)):
                p = self.d.locals[k]
                p.x, p.z = x, 0
                self.plan(k, "chat", other)
            for i in range(80):
                now = self.t + i / 10
                self.w.tick(now, 0.1)
                for k in ("Coco", "Kai"):
                    if self.d.minds[k].step:
                        await self.d.think(self.d.locals[k], now)
            self.assertTrue(all(self.d.minds[k].step is None for k in ("Coco", "Kai")))
            self.assertTrue(self.d.minds["Kai"].bonds["Coco"]["count"] >= 2)
        self.control("pause", "Kai")
        await self.d.sync()
        self.assertFalse(self.d.locals["Kai"].autonomous)
        self.assertTrue(self.d.locals["Coco"].autonomous)
        self.control("permissions", "Coco", "Kai", trade=False, buy=False)
        self.control("resume", "Kai")
        await self.d.sync()
        self.assertTrue(self.d.locals["Kai"].autonomous)
        self.assertNotIn("offer", self.d.context(self.d.locals["Kai"])["actions"])
        self.assertTrue(npcs.overview(self.engine, self.w.summary(), "Coco")["applied"])
        self.control("replan", "Kai")
        await self.d.sync()
        self.assertIsNone(self.d.minds["Kai"].step)

    async def test_friend_trade_and_visit(self):
        d = self.d
        p, q = d.locals["Mia"], d.locals["Pip"]
        for a in [p, q]:
            post = self.w.life.points["post"]
            a.x, a.z = post["x"], post["z"]
            self.assertTrue((await d.order(a, "start", item="mail"))[0])
            job = self.w.economy.views[a.character]["job"]
            a.x, a.z = [self.w.life.points["cafe"][v] for v in ("x", "z")]
            self.assertTrue((await d.order(a, "pickup", ref=job["id"]))[0])
            a.x, a.z = post["x"], post["z"]
            self.assertTrue((await d.order(a, "deliver", ref=job["id"]))[0])
        await d.social(p, "request", "Pip")
        await d.social(q, "accept", "Mia")
        self.assertEqual(self.w.social.status("Mia", "Pip"), "friend")
        self.assertTrue((await d.order(p, "buy", item="card"))[0])
        self.assertTrue(
            (await d.order(p, "offer", target="Pip", item="card", price=4))[0]
        )
        self.assertTrue(
            (await d.order(q, "accept", ref=self.w.economy.offers["Pip"]["id"]))[0]
        )
        self.assertEqual(self.w.economy.views["Pip"]["bag"], {"card": 1})
        p.x, p.z = q.x, q.z = DOOR
        self.plan("Mia", "invite", "Pip")
        await d.think(p, self.t)
        self.plan("Pip", "join")
        await d.think(q, self.t)
        self.assertEqual(q.room, "Mia")
        self.w.tick(self.t, 0.1)
        self.assertTrue(self.w.life.npcs["Pip"]["indoor"])
        self.control("pause", "Mia")
        await d.sync()
        self.assertIsNone(q.room)

    async def test_inference_and_budget(self):
        self.w.brain.key = "mock"
        db.control(
            self.engine,
            self.admin,
            db.Options(models=True, inputPrice=1.0, outputPrice=1.0, dayCost=1.0),
        )
        await self.d.sync()
        with patch("backend.autonomy.httpx.AsyncClient.post", new=simulate_model):
            for i, (k, p) in enumerate(self.d.locals.items()):
                now = self.t + 7 * i
                await self.d.think(p, now)
                await self.d.minds[k].pending
                await self.d.think(p, now + 1)
            rows = npcs.overview(self.engine, self.w.summary())["rows"]
            self.assertTrue(
                all(
                    r["lastSuccess"] and r["runtime"]["driver"] == "DeepSeek"
                    for r in rows
                )
            )
            db.control(
                self.engine,
                self.admin,
                db.Options(
                    models=True, inputPrice=1.0, outputPrice=1.0, dayCost=0.00001
                ),
            )
            self.control("replan", "Kai")
            await self.d.sync()
            p = self.d.locals["Kai"]
            await self.d.think(p, self.t + 100)
            await self.d.minds["Kai"].pending
            await self.d.think(p, self.t + 101)
            self.assertIn("预算", self.d.minds["Kai"].fallback)
            self.assertEqual(db.metrics(self.engine)["calls"], 6)

    async def test_human_consent_and_conversation(self):
        from checks.test_autonomy import seed
        from backend.models import Command, SocialCommand

        key = seed(self.store, self.w, 1)[0]
        await self.d.sync()
        player = self.w.social.online[key]
        player.session = "connected"
        self.d.drive(player, Command(type="takeover"), False)
        kai = self.d.locals["Kai"]
        player.x, player.z = 0, 0
        kai.x, kai.z = 1, 0
        self.plan("Kai", "friend", key)
        await self.d.think(kai, self.t)
        self.assertEqual(self.w.social.status(key, "Kai"), "incoming")
        await self.w.social.act(
            player, SocialCommand(type="social", action="decline", target="Kai"), self.t
        )
        self.plan("Kai", "friend", key)
        await self.d.think(kai, self.t + 5)
        self.assertIsNone(self.w.social.status(key, "Kai"))
        cmd = Command(type="say", npc="Kai", text="最近在做什么？")
        self.w.actions.act(player, cmd, self.t + 6)
        await self.d.think(kai, self.t + 9)
        self.assertEqual(player.activity.messages[-1]["uid"], "npc:Kai")
        self.assertFalse(player.autonomous)
        self.assertTrue(all(p.autonomous for p in self.d.locals.values()))

    async def test_clerk_does_not_block_appointments(self):
        from backend.models import Join

        p = self.w.join(Join(type="join", kind="player", name="游客", id="Kai"))
        place = self.w.actions.nav.places["cafe"]
        clerk = self.d.locals["Mia"]
        clerk.x, clerk.z = place["x"] + 0.69, place["z"] + 0.15
        self.w.actions.meet(p, place, None, False, self.t)
        self.assertTrue(p.activity.meeting)
        guest = self.w.residents[p.activity.meeting.guest]
        self.assertNotEqual(guest.activity.route[-1], (clerk.x, clerk.z))
        self.w.actions.finish(p, "结束")
        self.assertEqual(len(self.w.residents), 1)

    async def test_fair_planning_during_rest(self):
        self.w.brain.key = "mock"
        db.control(
            self.engine,
            self.admin,
            db.Options(models=True, inputPrice=1.0, outputPrice=1.0, dayCost=1.0),
        )
        await self.d.sync()
        with patch("backend.autonomy.httpx.AsyncClient.post", new=simulate_model):
            for i in range(6):
                now = self.t + 6 * i
                for k, p in self.d.turn_order():
                    m = self.d.minds[k]
                    m.due = now + 35
                    await self.d.think(p, now)
                    if m.pending:
                        await m.pending
                        m.due = now
                        await self.d.think(p, now)
            rows = npcs.overview(self.engine, self.w.summary())["rows"]
            self.assertEqual([r["calls"] for r in rows], [1] * 6)
