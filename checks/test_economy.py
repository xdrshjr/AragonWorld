"""Accounting invariants and race conditions using independent SQL connections."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from backend import ledger
from backend.models import EconomyCommand, Join
from backend.common import catalog
from backend.store import ProfileStore, wallets, users, characters, stock, uid
from backend.world import World
from backend.recovery import Recovery


def command(op, **fields):
    fields.setdefault("request", uid())
    return EconomyCommand(type="economy", action=op, **fields)


class EconomyTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.db = ProfileStore(self.path)
        self.engine = self.db.engine
        self.addCleanup(self.engine.dispose)
        self.keys = [uid(), uid()]
        self.stamp = int(time.time())
        self.day = self.stamp // ledger.DAY
        with self.engine.begin() as c:
            c.execute(
                users.insert().values(
                    username="local", id="one", hash="unused", created=0
                )
            )
            for key in self.keys:
                c.execute(
                    characters.insert().values(
                        id=key, owner="one", payload='{"name":"p"}', created=0
                    )
                )

    def run_op(self, cmd, index=0, near=("post",), opened=(), offer=None):
        return ledger.transact(
            self.engine,
            self.keys[index],
            "player",
            cmd,
            near,
            opened,
            self.stamp,
            offer,
        )

    def state(self, index=0):
        return ledger.load(self.engine, self.keys[index], self.day)[0]

    def fund(self):
        with self.engine.begin() as c:
            for key in self.keys:
                c.execute(
                    wallets.insert().values(character=key, coins=1000, day=self.day)
                )

    def test_delivery_and_cancel(self):
        self.assertTrue(self.run_op(command("start", item="mail"))[0])
        ref = self.state()["job"]["id"]
        self.assertFalse(self.run_op(command("deliver", ref=ref))[0])
        self.assertFalse(self.run_op(command("pickup", ref=ref))[0])
        self.assertTrue(self.run_op(command("pickup", ref=ref), near=["cafe"])[0])
        self.assertTrue(self.run_op(command("cancel", ref=ref))[0])
        self.assertFalse(self.run_op(command("deliver", ref=ref))[0])
        self.assertEqual(self.state()["coins"], 0)
        for i in range(ledger.LIMIT):
            self.assertTrue(self.run_op(command("start", item="mail"))[0])
            ref = self.state()["job"]["id"]
            self.assertTrue(self.run_op(command("pickup", ref=ref), near=["cafe"])[0])
            delivery = command("deliver", ref=ref)
            self.assertTrue(self.run_op(delivery)[0])
            self.assertTrue(self.run_op(delivery)[0])
            self.assertFalse(self.run_op(command("deliver", ref=ref))[0])
            if not i:
                self.assertTrue(self.run_op(command("buy", item="card"))[0])
                self.assertTrue(self.run_op(command("use", item="card"))[0])
        self.assertEqual(self.state()["coins"], 12 * ledger.LIMIT - 3 + 2)
        self.assertFalse(self.run_op(command("start", item="mail"))[0])
        self.stamp += ledger.DAY
        self.assertTrue(self.run_op(command("start", item="mail"))[0])

    def test_purchase_replay_on_reopen(self):
        self.fund()
        cmd = command("buy", item="card", quantity=2)
        self.assertTrue(self.run_op(cmd)[0])
        reopened = ProfileStore(self.path)
        self.addCleanup(reopened.engine.dispose)
        self.assertTrue(
            ledger.transact(
                reopened.engine, self.keys[0], "player", cmd, [], [], self.stamp
            )[0]
        )
        self.assertFalse(
            self.run_op(command("buy", item="card", request=cmd.request))[0]
        )
        self.assertEqual(self.state()["bag"], {"card": 2})
        self.assertEqual(self.state()["coins"], 994)
        self.assertEqual(len(self.state()["history"]), 1)

    def test_simultaneous_last_item_and_same_request(self):
        self.fund()
        with self.engine.begin() as c:
            c.execute(stock.insert().values(day=self.day, item="card", remaining=1))
        with ThreadPoolExecutor(max_workers=4) as workers:
            purchases = list(
                workers.map(
                    lambda i: self.run_op(command("buy", item="card"), i), [0, 1]
                )
            )
            self.assertEqual(sum(x[0] for x in purchases), 1)
            self.assertEqual(sum(self.state(i)["coins"] for i in range(2)), 1997)
            self.assertEqual(
                sum(self.state(i)["bag"].get("card", 0) for i in range(2)), 1
            )
            cmd = command("buy", item="fruit")
            results = list(
                workers.map(
                    lambda _: self.run_op(cmd, near=["market"], opened=["market"]),
                    range(4),
                )
            )
            self.assertTrue(all(x[0] for x in results))
            self.assertEqual(self.state()["bag"]["fruit"], 1)
        self.assertEqual(
            ledger.load(self.engine, self.keys[0], self.day + 1)[1]["card"], 60
        )

    def test_rollback_before_commit(self):
        self.fund()
        cmd = command("buy", item="card", quantity=3)
        with patch.object(
            ledger, "view", side_effect=RuntimeError("simulated write failure")
        ):
            with self.assertRaises(RuntimeError):
                self.run_op(cmd)
        data, counts = ledger.load(self.engine, self.keys[0], self.day)
        self.assertEqual(
            (data["coins"], data["bag"], data["history"], counts["card"]),
            (1000, {}, [], 60),
        )
        self.assertTrue(self.run_op(cmd)[0])

    def test_capacity_and_hours(self):
        self.assertFalse(self.run_op(command("buy", item="card"))[0])
        with self.engine.begin() as c:
            c.execute(wallets.update().values(coins=100))
        self.assertFalse(self.run_op(command("buy", item="fruit"), near=["market"])[0])
        self.assertFalse(self.run_op(command("buy", item="card"), near=[])[0])
        for n in [10, 10, 4]:
            self.assertTrue(self.run_op(command("buy", item="card", quantity=n))[0])
        self.assertFalse(self.run_op(command("buy", item="card"))[0])
        self.assertTrue(self.run_op(command("use", item="card", quantity=10))[0])
        self.assertFalse(self.run_op(command("use", item="card", quantity=3))[0])
        self.assertEqual(self.state()["bag"], {"card": 14})

    def test_friend_sale_conservation(self):
        self.fund()
        self.run_op(command("buy", item="card"))
        offer = dict(
            id=uid(),
            price=6,
            item="card",
            kind="agent",
            seller=self.keys[0],
            buyer=self.keys[1],
        )
        cmd = command("accept", ref=offer["id"])
        with patch.object(
            ledger, "view", side_effect=RuntimeError("simulated write failure")
        ):
            with self.assertRaises(RuntimeError):
                self.run_op(cmd, 1, offer=offer)
        self.assertEqual(self.state()["bag"], {"card": 1})
        self.assertTrue(self.run_op(cmd, 1, offer=offer)[0])
        self.assertTrue(self.run_op(cmd, 1)[0])
        self.assertFalse(self.run_op(command("accept", ref=uid()), 1)[0])
        self.assertEqual(self.state()["coins"], 1003)
        self.assertEqual(self.state(1)["coins"], 994)
        self.assertFalse(self.state()["bag"])
        self.assertEqual(self.state(1)["bag"], {"card": 1})
        order = self.state()["history"][0]["order_id"]
        rows = ledger.overview(self.engine, order)["entries"]
        self.assertEqual(len(rows), 2)
        for k in ("amount", "quantity"):
            self.assertEqual(sum(entry[k] for entry in rows), 0)

    def test_world_permissions_and_withdrawal(self):
        async def scenario():
            self.fund()
            self.run_op(command("buy", item="card"))
            w = World(catalog())
            w.recovery = Recovery(w, self.db)
            e = w.economy
            p, q = [
                w.join(Join(type="join", kind=kind, id="Mia", name="Mia"))
                for kind in ("player", "agent")
            ]
            for person, key in zip((p, q), self.keys):
                person.character = key
                await w.social.connect(person)
                await e.connect(person)
            quote = command("offer", item="card", target=q.character, price=6)
            await e.act(p, quote, 1)
            self.assertFalse(e.offers)
            w.social.views[p.character]["contacts"][q.character] = {"status": "friend"}
            await e.act(p, quote, 2)
            ref = e.offers[p.character]["id"]
            await e.act(q, command("accept", ref=ref), 3, remote=True)
            self.assertEqual(self.state()["coins"], 997)
            await e.act(p, command("withdraw", ref=ref), 4)
            await e.act(q, command("accept", ref=ref), 5)
            self.assertFalse(e.offers)
            await e.act(
                p, command("offer", item="card", target=q.character, price=6), 6
            )
            e.disconnect(q)
            self.assertIsNone(e.views[p.character]["offer"])
            self.assertEqual(self.state()["bag"], {"card": 1})

        asyncio.run(scenario())
