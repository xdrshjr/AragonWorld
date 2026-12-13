import math
import unittest

from backend.common import catalog
from backend.models import Input, Command, Join
from backend.world import World


class OutingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World(catalog())

    def setUp(self):
        self.world.residents.clear()
        self.actions = self.world.actions
        self.nav = self.actions.nav
        self.player = self.world.join(
            Join(type="join", kind="player", name="晴天", id="Mia")
        )
        self.agent = self.world.join(
            Join(type="join", kind="agent", name="小白", id="Pip")
        )
        self.now = 0

    def advance(self, seconds):
        for _ in range(round(seconds * 15)):
            self.now += 1 / 15
            for actor in list(self.world.residents.values()):
                if not self.actions.walk(actor, self.now, 1 / 15):
                    actor.advance(self.now, 1 / 15, self.world)
                self.assertTrue(self.world.free(actor.x, actor.z))
            self.actions.update(self.now)

    def command(self, op, actor=None, **args):
        self.actions.act(actor or self.player, Command(type=op, **args), self.now)

    def test_all_interaction_points(self):
        self.assertEqual(len(self.nav.places), 8)
        for place in self.nav.places.values():
            for side in (-1, 0, 1):
                start = (-8, 4) if side == 1 else (0, -3.74)
                end = (place["x"] + side * 0.69, place["z"] + (0.15 if side else 0))
                route = self.nav.path(start, end)
                self.assertIsNotNone(route, place)
                for q in route:
                    self.assertTrue(self.nav.clear(start, q))
                    start = q
                self.assertEqual(start, end)
        self.assertIsNone(self.nav.path((0, 0), (0, -10)))
        self.assertIsNone(self.nav.path((0, 0), (31, 0)))
        self.assertTrue(
            any(abs(x + 5) < 1.5 for x, z in self.nav.path((-2, 4), (-2, -4)))
        )

    def test_interaction_and_chat(self):
        self.world.life.update(10 * 120)
        p = self.player
        self.command("interact", place="cafe")
        self.assertIn("靠近", p.activity.notice)
        for name, result in (
            ("cafe", "拿铁"),
            ("bench4", "歇"),
            ("mailbox1", "明信片"),
        ):
            self.command("navigate", place=name)
            self.advance(25)
            self.command("interact", place=name, request=name)
            self.assertIn(result, p.activity.notice)
            count = len(p.activity.history)
            self.command("interact", place=name)
            self.assertIn("已经", p.activity.notice)
            self.advance(3)
            self.command("interact", place=name, request=name)
            self.assertEqual(count, len(p.activity.history))
        self.command("say", text="远处")
        self.assertFalse(self.agent.activity.messages)
        self.advance(1)
        self.agent.x, self.agent.z = p.x, p.z
        self.command("say", text="近处")
        self.assertEqual(self.agent.activity.messages[-1]["text"], "近处")

    def test_invitation_and_disconnect(self):
        p, g = self.player, self.agent
        self.command("meet", place="cafe", partner=g.uid)
        self.assertFalse(g.activity.route)
        self.command("meet", g, place="cafe", partner=p.uid)
        self.advance(2)
        self.assertAlmostEqual(p.facing, math.pi / 2)
        self.assertAlmostEqual(g.facing, -math.pi / 2)
        self.advance(4)
        self.assertTrue(g.activity.meeting.ready)
        self.command("interact", g, place="cafe")
        self.assertIn("赴约成功", p.activity.notice)
        self.command("meet", place="bench2", partner=g.uid)
        self.command("meet", g, place="bench2", partner=p.uid)
        self.advance(1)
        self.actions.disconnect(g)
        self.assertIn("离线", p.activity.notice)
        self.assertFalse(p.activity.route)

    def test_block_takeover_complete(self):
        p = self.player
        self.agent.x, self.agent.z = 0.69, -6.08
        self.command("delegate", place="cafe")
        self.assertIn("入口", p.activity.notice)
        self.advance(0.3)
        self.command("delegate", place="bench2")
        self.advance(2)
        self.assertEqual(len(self.world.residents), 3)
        self.actions.act(p, Input(type="input", x=1), self.now)
        self.advance(1)
        self.assertEqual(p.activity.control, "manual")
        self.assertEqual(len(self.world.residents), 2)
        old = p.x, p.z
        self.advance(15)
        self.assertEqual(old, (p.x, p.z))
        self.command("delegate", place="mailbox2")
        self.advance(20)
        self.assertIn("赴约成功", p.activity.notice)
        self.assertEqual(len(self.world.residents), 2)
