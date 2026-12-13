import asyncio
import json
import unittest
from unittest.mock import patch
import time

from backend.brain import Plan, PlanError
from backend.common import catalog
from backend.life import schedule
from backend.models import Command, Join, Input
from backend.world import World


class LifeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World(catalog())

    def setUp(self):
        self.world.residents.clear()
        self.world.brain.calls.clear()
        self.world.brain.key = "mock"
        self.actor = self.world.join(
            Join(type="join", kind="player", name="岛民", id="Mia")
        )
        self.actor.character = "private-id"
        self.life = self.world.life
        self.life.update(10 * 120)
        self.a = self.actor.activity

    def test_hours_and_routes(self):
        for hour in range(24):
            self.life.update(120 * hour + 116)
            for key, npc in self.life.npcs.items():
                status, venue = schedule(key, hour)
                target = self.life._point(key, venue)
                self.assertTrue(self.world.free(npc["x"], npc["z"]))
                self.assertAlmostEqual(npc["x"], target[0], places=2)
                self.assertAlmostEqual(npc["z"], target[1], places=2)
                self.assertEqual(npc["status"], status)
        self.life.update(7 * 120 + 1)
        self.assertEqual(self.life.npcs["Mia"]["action"], "Walk")
        self.life.update(12 * 120 + 55)
        self.assertIn("朋友", self.life.npcs["Mia"]["status"])
        self.life.update(22 * 120)
        self.assertEqual(self.life.npcs["Mia"]["status"], "休息")
        for key, shop in self.life.shops.items():
            self.assertIsNotNone(self.life.nav.path((0, -3.74), (shop["x"], shop["z"])))
            self.actor.x, self.actor.z = shop["x"], shop["z"]
            cmd = Command(type="counter", place=key)
            self.world.actions.act(self.actor, cmd, 0)
            self.assertIn("打烊", self.a.notice)
            self.life.update(10 * 120)
            self.a.interact_after = 0
            self.world.actions.act(self.actor, cmd, 2)
            self.assertNotIn("打烊", self.a.notice)
            self.life.update(22 * 120)

    def test_model_executes_validated_plan(self):
        async def generate(key, context):
            self.assertNotIn("private-id", json.dumps(context))
            self.assertNotIn("岛民", json.dumps(context, ensure_ascii=False))
            return Plan(
                steps=[
                    {"action": "visit", "target": "mailbox1"},
                    {"action": "wave"},
                    {"action": "talk", "target": "Mia", "choice": "coffee"},
                ]
            )

        async def scenario():
            now = time.monotonic()
            self.world.actions.act(
                self.actor, Command(type="think", text="取信后找米娅"), now
            )
            await asyncio.sleep(0)
            for i in range(750):
                self.world.tick(now + i * 0.1, 0.1)
                if not self.a.mission:
                    break
            self.assertEqual(self.a.control, "manual")
            self.assertIn("完成委托", self.a.notice)
            self.assertEqual(self.a.memory["Mia"]["choice"], "coffee")
            self.assertTrue(any("明信片" in entry["text"] for entry in self.a.history))

        with patch("backend.brain.generate", generate):
            asyncio.run(scenario())

    def test_takeover_while_thinking(self):
        async def generate(*args):
            await asyncio.sleep(60)

        async def scenario():
            now = time.monotonic()
            cmd = Command(type="think", text="去花店")
            self.world.actions.act(self.actor, cmd, now)
            future = self.a.mission.future
            self.world.actions.act(self.actor, Input(type="input", x=1), now + 0.1)
            await asyncio.sleep(0)
            self.assertTrue(future.cancelled())
            self.assertEqual(self.a.control, "manual")
            self.assertFalse(self.a.route)
            self.world.actions.act(self.actor, cmd, now + 0.5)
            self.assertIn("稍后", self.a.notice)

        with patch("backend.brain.generate", generate):
            asyncio.run(scenario())

    def test_invalid_plan_and_unavailable_model(self):
        async def generate(*args):
            return Plan(steps=[{"action": "visit", "target": "unlisted"}])

        async def scenario():
            now = time.monotonic()
            cmd = Command(type="think", text="去海岛")
            self.world.actions.act(self.actor, cmd, now)
            await asyncio.sleep(0)
            self.world.tick(now + 0.1, 0.1)
            self.assertIn("未知地点", self.a.notice)
            self.assertEqual(self.a.control, "manual")
            self.assertFalse(self.a.route)
            self.world.brain.key = ""
            self.world.actions.act(self.actor, cmd, now + 10)
            self.assertIn("未配置", self.a.notice)

        with patch("backend.brain.generate", generate):
            asyncio.run(scenario())

    def test_closed_visit_and_wrong_order(self):
        self.life.update(0)
        for steps in (
            [dict(action="visit", target="cafe")],
            [dict(action="meet", target="cafe"), dict(action="wave")],
        ):
            with self.assertRaises(PlanError):
                self.world.brain.validate(Plan(steps=steps))
