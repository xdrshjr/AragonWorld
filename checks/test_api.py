import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app import app
from backend.models import Input, Join
from backend.store import ProfileStore


class TownTest(unittest.TestCase):
    def setUp(self):
        db_dir = tempfile.TemporaryDirectory()
        self.addCleanup(db_dir.cleanup)
        self.db = Path(db_dir.name) / "test.sqlite3"
        context = patch.dict(
            os.environ,
            BAY_DB=str(self.db),
            DATABASE_URL="",
            REDIS_URL="",
            BAY_GUESTS="1",
        )
        context.start()
        self.addCleanup(context.stop)
        self.client = self.enterContext(TestClient(app))

    def test_catalog_and_saves(self):
        data = self.client.get("/api/world").json()
        self.assertEqual(len(data["manifest"]["assets"]), 47)
        self.assertEqual(len(data["map"]["instances"]), 270)
        self.assertIsNone(self.client.get("/api/profile").json())
        data = dict(id="Pip", name="小雨", style=data["styles"]["presets"]["Pip"])
        self.assertEqual(self.client.put("/api/profile", json=data).json(), data)
        owner = self.client.cookies.get("bay_owner")
        self.assertEqual(ProfileStore(self.db).get(owner).model_dump(), data)
        self.assertEqual(
            self.client.put("/api/profile", json={**data, "name": " "}).status_code, 422
        )
        for key, bad in (
            ("hair", 2),
            ("skin", "blue"),
            ("extra", 9),
            ("bottom", False),
        ):
            invalid = {**data, "style": {**data["style"], key: bad}}
            self.assertEqual(
                self.client.put("/api/profile", json=invalid).status_code, 422
            )
        self.assertEqual(self.client.get("/api/profile").json(), data)
        self.client.cookies.clear()
        self.assertIsNone(self.client.get("/api/profile").json())

    def test_live(self):
        def join(ws, kind):
            ws.send_json(dict(type="join", kind=kind, id="Pip", name=kind))
            return ws.receive_json()["uid"]

        with self.client.websocket_connect("/ws/town") as a:
            player = join(a, "player")
            with self.client.websocket_connect("/ws/town") as b:
                agent = join(b, "agent")
                b.send_json(dict(type="input", x=1, z=1, run=True))
                seen = False
                for _ in range(8):
                    entities = {r["uid"]: r for r in a.receive_json()["residents"]}
                    if agent in entities and entities[agent]["action"] == "Run":
                        seen = True
                        self.assertEqual(entities[agent]["kind"], "agent")
                        self.assertIn(player, entities)
                        break
                self.assertTrue(seen)
                b.send_json(dict(type="input", x=0, z=0, wave=True))
                self.assertTrue(
                    any(
                        any(
                            r["action"] == "Wave" for r in a.receive_json()["residents"]
                        )
                        for _ in range(5)
                    )
                )
            self.assertTrue(
                any(len(a.receive_json()["residents"]) == 1 for _ in range(6))
            )
            self.assertEqual(self.client.get("/api/health").json()["online"], 1)
        with self.client.websocket_connect("/ws/town") as b:
            b.send_json({"type": "join", "kind": "agent", "name": "abc", "id": "fake"})
            with self.assertRaises(WebSocketDisconnect) as ctx:
                b.receive_json()
            self.assertEqual(ctx.exception.code, 1008)

    def test_accounts_and_roles(self):
        from backend.store import users

        c = self.client
        import secrets

        creds = {"username": "resident", "password": secrets.token_hex(16)}
        self.assertEqual(c.get("/api/admin/overview").status_code, 401)
        user = c.post("/api/auth/register", json=creds).json()
        self.assertEqual(c.get("/api/admin/overview").status_code, 403)
        self.assertEqual(c.post("/api/auth/register", json=creds).status_code, 409)
        original = user["active"]
        profile = c.get("/api/profile").json()
        profile["name"] = "绿茶"
        user = c.post("/api/characters", json=profile).json()
        self.assertNotEqual(user["active"], original)
        self.assertEqual(c.get("/api/profile").json(), profile)
        self.assertEqual(c.post("/api/characters/bad/select").status_code, 404)
        grant = c.post("/api/tickets", json={"kind": "agent"}).json()
        packet = dict(type="join", v=2, ticket=grant["ticket"])
        with c.websocket_connect("/ws/town") as ws:
            ws.send_json(packet)
            self.assertEqual(ws.receive_json()["v"], 2)
            person = ws.receive_json()["residents"][0]
            self.assertEqual(person["character_id"], user["active"])
            self.assertEqual(person["kind"], "agent")
            self.assertEqual(person["name"], "绿茶")
        with c.websocket_connect("/ws/town") as ws:
            ws.send_json(packet)
            with self.assertRaises(WebSocketDisconnect):
                ws.receive_json()
        self.assertEqual(c.post("/api/auth/logout").status_code, 200)
        self.assertIsNone(c.get("/api/auth/me").json()["user"])
        self.assertEqual(
            c.post("/api/tickets", json={"kind": "agent"}).status_code, 401
        )
        self.assertEqual(c.post("/api/auth/login", json=creds).status_code, 200)
        op = {"username": "operator", "password": secrets.token_hex(16)}
        admin = c.post("/api/auth/register", json=op).json()
        with app.state.store.engine.begin() as db:
            db.execute(
                users.update().where(users.c.id == admin["id"]).values(admin=True)
            )
        self.assertEqual(
            c.put(
                "/api/admin/accounts/" + user["id"], json={"disabled": True}
            ).status_code,
            200,
        )
        self.assertEqual(len(c.get("/api/admin/overview").json()["logs"]), 1)
        self.assertEqual(c.post("/api/auth/login", json=creds).status_code, 401)

    def test_legacy_import(self):
        from backend.manage import migrate

        c = self.client
        data = c.get("/api/world").json()
        profile = dict(name="原存档", id="Mia", style=data["styles"]["presets"]["Mia"])
        c.put("/api/profile", json=profile)
        target = ProfileStore(self.db.with_name("copy.db"))
        self.assertEqual(migrate(self.db, target)["copied"], 1)
        self.assertEqual(migrate(self.db, target)["skipped"], 1)
        self.assertEqual(target.get(c.cookies["bay_owner"]).model_dump(), profile)
        target.engine.dispose()

    def test_movement_rules(self):
        world = app.state.world
        self.assertFalse(world.free(0, -10))
        self.assertFalse(world.free(31, 0))
        self.assertEqual(world.elevation(2, 0), 0.016)
        self.assertEqual(world.elevation(2, -4), 0.112)
        p = world.join(Join(type="join", kind="agent", name="Pip", id="Pip"))
        now = time.monotonic()
        p.accept(Input(type="input", x=1, z=1), now)
        p.advance(now + 0.6, 0.08, world)
        self.assertEqual(p.motion, "Idle")
        world.residents.pop(p.uid)
