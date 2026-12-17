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
        reader = ProfileStore(self.db)
        self.addCleanup(reader.engine.dispose)
        self.assertEqual(reader.get(owner).model_dump(), data)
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

    def leave(self, socket):
        # Wait for the asynchronous final save before TestClient cancels the scope.
        socket.close()
        for _ in range(100):
            if not app.state.world.residents:
                return
            time.sleep(0.02)
        self.fail("Character did not leave")

    def test_agent_attachment_and_takeover(self):
        import secrets

        c = self.client
        c.post(
            "/api/auth/register",
            json={"username": "traveler", "password": secrets.token_hex(16)},
        )

        def join(socket, kind="player"):
            grant = c.post("/api/tickets", json={"kind": kind}).json()
            socket.send_json(
                dict(type="join", v=2, ticket=grant["ticket"], attach=kind == "agent")
            )
            return socket.receive_json()["uid"]

        def until(socket, predicate):
            for _ in range(20):
                state = socket.receive_json()
                if predicate(state["self"]):
                    return state
            self.fail("Expected activity state")

        with c.websocket_connect("/ws/town") as player:
            uid = join(player)
            with c.websocket_connect("/ws/town") as denied:
                with self.assertRaises(WebSocketDisconnect):
                    join(denied, "agent")
            player.send_json({"type": "allow"})
            until(player, lambda a: a["control"] == "waiting")
            with c.websocket_connect("/ws/town") as agent:
                self.assertEqual(join(agent, "agent"), uid)
                agent.send_json(dict(type="navigate", place="bench4"))
                moving = until(
                    player, lambda a: a["control"] == "remote" and a["route"]
                )
                self.assertEqual(len(moving["residents"]), 1)
                player.send_json({"type": "takeover"})
                stopped = until(player, lambda a: a["control"] == "manual")
                self.assertFalse(stopped["self"]["route"])
                with self.assertRaises(WebSocketDisconnect) as closed:
                    for _ in range(12):
                        agent.receive_json()
                self.assertEqual(closed.exception.code, 4002)
                self.assertEqual(
                    player.receive_json()["residents"][0]["x"],
                    stopped["residents"][0]["x"],
                )
            player.send_json(dict(type="delegate", place="bench1"))
            until(player, lambda a: a["control"] == "helper")
            self.leave(player)
        with c.websocket_connect("/ws/town") as again:
            join(again)
            state = again.receive_json()
            self.assertEqual(len(state["residents"]), 2)
            self.assertEqual(state["self"]["control"], "helper")
            self.assertEqual(state["self"]["place"], "bench1")
            self.assertTrue(state["self"]["route"])
            history = str(state["self"]["history"])
            self.assertIn("离线", history)
            self.assertIn("收回控制权", history)
            self.leave(again)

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
            self.leave(ws)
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
        denied = c.post("/api/auth/login", json=creds)
        self.assertEqual(denied.status_code, 401)
        self.assertEqual(denied.json()["detail"], "账号已停用，请联系管理员恢复")
        self.assertEqual(
            c.post(
                "/api/auth/login",
                json={"username": "resident", "password": secrets.token_hex(16)},
            ).json()["detail"],
            "账号或密码错误，或账号已停用",
        )

    def test_citizen_admin(self):
        import secrets
        from backend.store import users

        c = self.client
        path = "/api/admin/npcs"
        self.assertEqual(c.get(path).status_code, 401)
        admin = c.post(
            "/api/auth/register",
            json={"username": "operator", "password": secrets.token_hex(16)},
        ).json()
        self.assertEqual(c.get(path).status_code, 403)
        with app.state.store.engine.begin() as db:
            db.execute(
                users.update().where(users.c.id == admin["id"]).values(admin=True)
            )
        roster = c.get(path).json()
        self.assertEqual(len(roster["rows"]), 6)
        self.assertTrue(roster["local"])
        self.assertEqual(
            c.put(
                "/api/admin/agents",
                json={"models": True, "dayCost": 1, "inputPrice": 1, "outputPrice": 1},
            ).status_code,
            422,
        )
        policy = c.get(path + "/Mia").json()["policy"]
        policy.update(
            persona="爱看书",
            wish="交朋友",
            profession="vendor",
            workplace="market",
            daily=25,
        )
        self.assertEqual(c.put(path + "/Mia", json=policy).status_code, 200)
        self.assertEqual(c.put(path + "/Mia", json=policy).status_code, 409)
        self.assertEqual(c.get(path + "/Mia").json()["policy"]["daily"], 25)
        self.assertEqual(c.get("/api/characters/Mia/memories").status_code, 404)
        self.assertEqual(
            c.post(
                path + "/control", json={"action": "pause", "ids": [admin["active"]]}
            ).status_code,
            422,
        )
        self.assertEqual(
            c.post(
                path + "/control",
                json={
                    "action": "permissions",
                    "ids": ["Kai"],
                    "changes": {"enabled": False},
                },
            ).status_code,
            422,
        )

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

    def test_disabled_account_guidance(self):
        import secrets
        from backend.store import users

        c = self.client
        creds = {"username": "sleepy", "password": secrets.token_hex(16)}
        user = c.post("/api/auth/register", json=creds).json()
        op = {"username": "operator", "password": secrets.token_hex(16)}
        admin = c.post("/api/auth/register", json=op).json()
        with app.state.store.engine.begin() as db:
            db.execute(
                users.update().where(users.c.id == admin["id"]).values(admin=True)
            )
        self.assertEqual(
            c.put("/api/admin/accounts/" + user["id"], json={"disabled": True}).status_code,
            200,
        )
        disabled = c.post("/api/auth/login", json=creds)
        self.assertEqual(disabled.status_code, 401)
        self.assertEqual(disabled.json()["detail"], "账号已停用，请联系管理员恢复")
        wrong = c.post(
            "/api/auth/login",
            json={"username": "sleepy", "password": secrets.token_hex(16)},
        )
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(wrong.json()["detail"], "账号或密码错误，或账号已停用")
        unknown = c.post(
            "/api/auth/login",
            json={"username": "nobody_here", "password": secrets.token_hex(16)},
        )
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(unknown.json()["detail"], "账号或密码错误，或账号已停用")

    def test_unknown_user_verify_once(self):
        import secrets
        import backend.store as store

        class SpyHasher:
            def __init__(self, inner):
                self.inner = inner
                self.verifies = 0
                self.hashes = 0

            def verify(self, *args, **kwargs):
                self.verifies += 1
                return self.inner.verify(*args, **kwargs)

            def hash(self, *args, **kwargs):
                self.hashes += 1
                return self.inner.hash(*args, **kwargs)

            def __getattr__(self, name):
                return getattr(self.inner, name)

        spy = SpyHasher(store.hasher)
        with patch.object(store, "hasher", spy):
            response = self.client.post(
                "/api/auth/login",
                json={"username": "ghost_user", "password": secrets.token_hex(16)},
            )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(spy.verifies, 1)

    def test_duplicate_register_skips_hash(self):
        import secrets
        import backend.store as store

        class SpyHasher:
            def __init__(self, inner):
                self.inner = inner
                self.verifies = 0
                self.hashes = 0

            def verify(self, *args, **kwargs):
                self.verifies += 1
                return self.inner.verify(*args, **kwargs)

            def hash(self, *args, **kwargs):
                self.hashes += 1
                return self.inner.hash(*args, **kwargs)

            def __getattr__(self, name):
                return getattr(self.inner, name)

        creds = {"username": "twice", "password": secrets.token_hex(16)}
        self.client.post("/api/auth/register", json=creds)
        spy = SpyHasher(store.hasher)
        with patch.object(store, "hasher", spy):
            again = self.client.post("/api/auth/register", json=creds)
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json()["detail"], "该用户名已被使用")
        self.assertEqual(spy.hashes, 0)

    def test_argon2_defaults_and_env(self):
        import backend.store as store

        self.assertEqual(store.hasher.time_cost, 2)
        self.assertEqual(store.hasher.memory_cost, 19456)
        self.assertEqual(store.hasher.parallelism, 1)
        with patch.dict(
            os.environ,
            {
                "BAY_ARGON2_TIME_COST": "4",
                "BAY_ARGON2_MEMORY_COST": "65536",
                "BAY_ARGON2_PARALLELISM": "2",
            },
        ):
            custom = store.make_hasher()
        self.assertEqual(custom.time_cost, 4)
        self.assertEqual(custom.memory_cost, 65536)
        self.assertEqual(custom.parallelism, 2)

    def test_login_rehashes_old_password(self):
        import secrets
        from argon2 import PasswordHasher, Type
        import backend.store as store

        import json

        c = self.client
        password = secrets.token_hex(16)
        old = PasswordHasher(type=Type.ID, time_cost=3, memory_cost=65536, parallelism=4)
        old_hash = old.hash(password)
        account_id = "legacy-user"
        preset = c.get("/api/world").json()["styles"]["presets"]["Leo"]
        profile = json.dumps(
            {"name": "旧人", "id": "Leo", "style": preset}, ensure_ascii=False
        )
        with app.state.store.engine.begin() as db:
            db.execute(
                store.users.insert().values(
                    id=account_id,
                    username="legacy",
                    hash=old_hash,
                    created=int(time.time()),
                )
            )
            db.execute(
                store.characters.insert().values(
                    id="legacy-char",
                    owner=account_id,
                    payload=profile,
                    created=int(time.time()),
                )
            )
        response = c.post(
            "/api/auth/login", json={"username": "legacy", "password": password}
        )
        self.assertEqual(response.status_code, 200)
        with app.state.store.engine.connect() as db:
            new_hash = db.scalar(
                store.sa.select(store.users.c.hash).where(store.users.c.id == account_id)
            )
        self.assertIn("m=19456,t=2,p=1", new_hash)

    def test_auth_server_timing(self):
        import secrets

        c = self.client
        creds = {"username": "timed", "password": secrets.token_hex(16)}
        registered = c.post("/api/auth/register", json=creds)
        self.assertEqual(registered.status_code, 201)
        self.assertIn("app;dur=", registered.headers["Server-Timing"])
        self.assertIn("authenticate;dur=", registered.headers["Server-Timing"])
        logged_in = c.post("/api/auth/login", json=creds)
        self.assertEqual(logged_in.status_code, 200)
        self.assertIn("app;dur=", logged_in.headers["Server-Timing"])
        self.assertIn("session;dur=", logged_in.headers["Server-Timing"])
        ticket = c.post("/api/tickets", json={"kind": "player"})
        self.assertEqual(ticket.status_code, 200)
        self.assertIn("app;dur=", ticket.headers["Server-Timing"])
        self.assertIn("issue;dur=", ticket.headers["Server-Timing"])

    def test_register_character_name(self):
        import secrets

        c = self.client
        long_name = "auditprobe_20261217"  # 19 位
        pw = secrets.token_hex(16)
        # 1) 长用户名、未提供显示名：不得静默截断，必须 422 且不建账号
        res = c.post("/api/auth/register", json={"username": long_name, "password": pw})
        self.assertEqual(res.status_code, 422)
        self.assertIn("character_name", res.json()["detail"])
        self.assertEqual(
            c.post("/api/auth/login", json={"username": long_name, "password": pw}).status_code,
            401,
        )
        # 2) 长用户名 + 自填显示名：201，角色名就是用户填写的值
        res = c.post(
            "/api/auth/register",
            json={"username": long_name, "password": pw, "character_name": "海风新人"},
        )
        self.assertEqual(res.status_code, 201)
        account = res.json()
        self.assertEqual(account["characters"][0]["profile"]["name"], "海风新人")
        # 3) 已有登录会话可直接访问 /api/profile 得到同一名字（与现有契约一致）
        self.assertEqual(c.get("/api/profile").json()["name"], "海风新人")
        # 4) 17 字符显示名无效
        c.post("/api/auth/logout")
        res = c.post(
            "/api/auth/register",
            json={"username": "short_user", "password": pw, "character_name": "x" * 17},
        )
        self.assertEqual(res.status_code, 422)
        # 5) <=16 位用户名不传 character_name：兼容原行为
        res = c.post("/api/auth/register", json={"username": "short_user", "password": pw})
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()["characters"][0]["profile"]["name"], "short_user")
        # 6) 登录仍只接受 {username, password}
        self.assertEqual(c.post("/api/auth/logout").status_code, 200)
        login = c.post("/api/auth/login", json={"username": "short_user", "password": pw})
        self.assertEqual(login.status_code, 200)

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
