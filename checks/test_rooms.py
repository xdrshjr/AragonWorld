"""集成：线路路由 / 观战 / 租约竞争 / 跨进程配额（单测级，进程内共享 DB）。"""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend import agency_store as db
from backend.common import catalog
from backend.director import Director
from backend.models import Credentials, Profile
from backend.recovery import Recovery
from backend.store import ProfileStore
from backend.world import World


class RoomsApiTest(unittest.TestCase):
    def setUp(self):
        from backend.app import app as local_app

        self.app = local_app
        db_dir = tempfile.TemporaryDirectory()
        self.addCleanup(db_dir.cleanup)
        self.db = Path(db_dir.name) / "rooms.sqlite3"
        self.env = patch.dict(
            os.environ,
            BAY_DB=str(self.db),
            DATABASE_URL="",
            REDIS_URL="",
            BAY_GUESTS="0",
            BAY_ROOM="breeze",
            BAY_ROOMS="",
            BAY_CAPACITY="32",
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = self.enterContext(TestClient(self.app))
        self.client.post(
            "/api/auth/register",
            json={"username": "traveler", "password": "password1234"},
        )

    def test_ws_wrong_room_route_rejected(self):
        with self.client.websocket_connect("/ws/town/shard-2") as ws:
            msg = ws.receive_json()
            self.assertEqual(msg["type"], "rejected")
            self.assertEqual(msg["reason"], "wrong_room")
            self.assertEqual(msg["room"], "breeze")
            with self.assertRaises(WebSocketDisconnect) as ctx:
                ws.receive_json()
            self.assertEqual(ctx.exception.code, 4010)

    def test_spectate_readonly_flow(self):
        grant = self.client.post(
            "/api/tickets", json={"kind": "player", "spectate": True}
        ).json()
        self.assertTrue(grant["spectate"])
        self.assertEqual(grant["room"], "breeze")
        with self.client.websocket_connect("/ws/town") as ws:
            ws.send_json({"type": "join", "v": 2, "ticket": grant["ticket"], "spectate": True})
            welcome = ws.receive_json()
            self.assertEqual(welcome["type"], "welcome")
            self.assertTrue(welcome.get("spectator"))
            # 只读提示帧：首条非 depart 命令回一次
            ws.send_json({"type": "input", "x": 1, "z": 0})
            got_state = False
            got_prompt = False
            for _ in range(30):
                frame = ws.receive_json()
                if frame.get("type") == "spectate":
                    got_prompt = True
                    self.assertTrue(frame.get("readonly"))
                elif frame.get("type") == "state":
                    got_state = True
                    self.assertTrue(frame.get("spectate"))
                    self.assertNotIn("social", frame["self"])
                    self.assertNotIn("economy", frame["self"])
                    self.assertNotIn("home", frame["self"])
                    self.assertNotIn("agency", frame["self"])
                    self.assertNotIn("memory", frame["self"])
                if got_state and got_prompt:
                    break
            self.assertTrue(got_state)
            self.assertTrue(got_prompt)
            ws.send_json({"type": "depart"})
            with self.assertRaises(WebSocketDisconnect):
                for _ in range(50):
                    ws.receive_json()
        # 观战者不占容量
        self.assertEqual(len(self.app.state.world.residents), 0)

    def test_spectate_denied_without_ticket_flag(self):
        grant = self.client.post("/api/tickets", json={"kind": "player"}).json()
        self.assertFalse(grant.get("spectate"))
        with self.client.websocket_connect("/ws/town") as ws:
            ws.send_json({"type": "join", "v": 2, "ticket": grant["ticket"], "spectate": True})
            msg = ws.receive_json()
            self.assertEqual(msg["type"], "rejected")
            self.assertEqual(msg["reason"], "spectate_denied")
            with self.assertRaises(WebSocketDisconnect) as ctx:
                ws.receive_json()
            self.assertEqual(ctx.exception.code, 4011)

    def test_rooms_and_health_endpoints(self):
        rooms = self.client.get("/api/rooms").json()
        self.assertIn("rooms", rooms)
        self.assertEqual(rooms["rooms"][0]["room"], "breeze")
        self.assertIn("queue", rooms)
        health = self.client.get("/api/health").json()
        self.assertEqual(health["status"], "ok")
        self.assertIn("rooms", health)
        self.assertEqual(health["online"], sum(r["online"] for r in health["rooms"]))

    def test_room_full_sends_rejected_frame(self):
        # 把本线容量压到 0，入场应收到 rejected:room_full 并以 1013 关闭
        self.app.state.world.capacity = 0
        try:
            grant = self.client.post("/api/tickets", json={"kind": "player"}).json()
            with self.client.websocket_connect("/ws/town") as ws:
                ws.send_json({"type": "join", "v": 2, "ticket": grant["ticket"]})
                msg = ws.receive_json()
                self.assertEqual(msg["type"], "rejected")
                self.assertEqual(msg["reason"], "room_full")
                with self.assertRaises(WebSocketDisconnect) as ctx:
                    ws.receive_json()
                self.assertEqual(ctx.exception.code, 1013)
        finally:
            self.app.state.world.capacity = 32


class LeaseTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = ProfileStore(Path(temp.name) / "lease.sqlite3")
        self.engine = self.store.engine
        self.addCleanup(self.engine.dispose)
        self.data = catalog()

    def _director(self, room, suffix=""):
        w = World(self.data)
        w.recovery = Recovery(w, self.store)
        d = Director(w, instance=f"host:1:{room}{suffix}")
        w.director = d
        return d

    async def test_claim_only_one_owner(self):
        d1 = self._director("breeze")
        d2 = self._director("shard-2")
        until = db.now() + 15
        self.assertTrue(db.claim(self.engine, "Kai", "breeze", d1.instance, until))
        self.assertFalse(db.claim(self.engine, "Kai", "shard-2", d2.instance, until))
        self.assertTrue(db.owns(self.engine, "Kai", d1.instance))
        self.assertFalse(db.owns(self.engine, "Kai", d2.instance))
        # 同进程前缀可接管（同一时刻只允许一个进程持有）
        d1b = self._director("breeze", "-b")
        self.assertTrue(
            db.claim(self.engine, "Kai", "breeze", d1b.instance, until, False, "host:1:")
        )
        self.assertFalse(db.owns(self.engine, "Kai", d1.instance))
        # force=True 直接覆盖
        self.assertTrue(
            db.claim(self.engine, "Kai", "shard-2", d2.instance, until, force=True)
        )
        self.assertTrue(db.owns(self.engine, "Kai", d2.instance))
        # 释放后另一进程可接管
        db.release(self.engine, d2.instance, ["Kai"])
        self.assertFalse(db.owns(self.engine, "Kai", d2.instance))
        self.assertTrue(db.claim(self.engine, "Kai", "breeze", d1.instance, until))

    async def test_assign_room_does_not_touch_lease(self):
        until = db.now() + 15
        self.assertTrue(db.claim(self.engine, "Mia", "breeze", "host:1:a", until))
        db.assign_room(self.engine, "Mia", "shard-2")
        self.assertEqual(db.room_of(self.engine, "Mia"), "breeze")
        self.assertTrue(db.owns(self.engine, "Mia", "host:1:a"))
        db.assign_room(self.engine, "Coco", "shard-2")
        self.assertEqual(db.room_of(self.engine, "Coco"), "shard-2")

    async def test_roster_filters_by_room(self):
        from backend.store import users, characters

        with self.engine.begin() as c:
            c.execute(
                users.insert().values(
                    id="owner-x", username="rosterowner", hash="!", created=1
                )
            )
            c.execute(
                characters.insert().values(
                    id="char-kai",
                    owner="owner-x",
                    payload=Profile(
                        id="Kai", name="凯", style=self.data["styles"]["presets"]["Kai"]
                    ).model_dump_json(),
                    created=1,
                )
            )
        db.save_policy(
            self.engine, "char-kai", db.Policy(enabled=True, room="shard-2")
        )
        db.assign_room(self.engine, "char-kai", "shard-2")
        _, rows_b = db.roster(self.engine, "breeze")
        _, rows_s = db.roster(self.engine, "shard-2")
        self.assertNotIn("char-kai", rows_b)
        self.assertIn("char-kai", rows_s)
        _, rows_all = db.roster(self.engine)
        self.assertIn("char-kai", rows_all)


class SharedQuotaTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = ProfileStore(Path(temp.name) / "quota.sqlite3")
        self.engine = self.store.engine
        self.addCleanup(self.engine.dispose)
        self.admin = {"username": "operator"}

    def test_reserve_is_globally_counted(self):
        db.control(
            self.engine,
            self.admin,
            db.Options(models=True, hourly=2, inputPrice=1.0, outputPrice=1.0, dayCost=1.0),
        )
        fb1 = {}
        fb2 = {}
        r1 = db.reserve(self.engine, "char-a", 12, fb1)
        r2 = db.reserve(self.engine, "char-b", 12, fb2)
        fb3 = {}
        r3 = db.reserve(self.engine, "char-c", 12, fb3)
        self.assertTrue(r1 and r2)
        self.assertIsNone(r3)
        self.assertEqual(fb3.get("error"), "达到每小时限额")

    def test_day_budget_shared(self):
        db.control(
            self.engine,
            self.admin,
            db.Options(models=True, hourly=600, inputPrice=1.0, outputPrice=1.0, dayCost=0.000001),
        )
        fb = {}
        self.assertIsNone(db.reserve(self.engine, "char-a", 12, fb))
        self.assertEqual(fb.get("error"), "今日剩余预算不足")


if __name__ == "__main__":
    unittest.main()
