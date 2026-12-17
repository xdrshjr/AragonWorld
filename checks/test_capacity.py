"""单测：容量/ TownFull / spawn_points / 凭证线路绑定 / 名册与排队原语。"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.common import (
    Presence,
    catalog,
    room_capacity,
    room_list,
    room_path,
)
from backend.models import Credentials, Join, Profile, TicketRequest
from backend.store import ProfileStore
from backend.world import TownFull, World, spawn_points


class CapacityTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = ProfileStore(Path(self.temp.name) / "cap.sqlite3")
        self.engine = self.store.engine
        self.addCleanup(self.engine.dispose)
        self.data = catalog()

    def test_room_capacity_and_list(self):
        with patch.dict(
            os.environ, BAY_ROOMS="breeze:48,shard-2:32", BAY_CAPACITY="20"
        ):
            self.assertEqual(room_capacity("breeze"), 48)
            self.assertEqual(room_capacity("shard-2"), 32)
            self.assertEqual(room_capacity("other"), 20)
            self.assertEqual(room_list(), [("breeze", 48), ("shard-2", 32)])
            self.assertEqual(room_path("breeze"), "/ws/town")
            self.assertEqual(room_path("shard-2"), "/ws/town/shard-2")
        with patch.dict(os.environ, BAY_ROOMS="", BAY_ROOM="solo", BAY_CAPACITY="16"):
            self.assertEqual(room_list(), [("solo", 16)])
            self.assertEqual(room_path("solo"), "/ws/town")

    def test_world_capacity_raises_town_full(self):
        world = World(self.data, capacity=2)
        for i in range(2):
            world.join(Join(type="join", kind="player", name="岛民" + str(i), id="Kai"))
        self.assertEqual(len(world.residents), 2)
        with self.assertRaises(TownFull):
            world.join(Join(type="join", kind="player", name="第三人", id="Kai"))

    def test_world_no_spawn_still_overflow(self):
        world = World(self.data, capacity=8)
        with patch("backend.world.spawn_points", return_value=[]):
            with self.assertRaises(OverflowError):
                world.join(Join(type="join", kind="player", name="无位", id="Kai"))

    def test_spawn_points_priority_and_density(self):
        old = [
            (i * 2.25, z)
            for z in (-3.74, -1.5, 0.75, 3.5, 5)
            for i in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6)
        ]
        pts32 = spawn_points(32)
        self.assertEqual(pts32[: len(old)], old)
        self.assertEqual(len(set(pts32)), len(pts32))
        world = World(self.data, capacity=48)
        for i in range(48):
            world.join(Join(type="join", kind="player", name="点" + str(i), id="Kai"))
        self.assertEqual(len(world.residents), 48)

    def _account(self, name):
        profile = Profile(name=name, id="Kai", style=self.data["styles"]["presets"]["Kai"])
        token = self.store.authenticate(
            Credentials(username=name, password="password1234"), profile
        )
        return self.store.session(token), token

    def test_consume_wrong_room_does_not_destroy(self):
        auth, token = self._account("traveler")
        request = TicketRequest(kind="player")
        grant = self.store.issue(auth, token, request, room="shard-2")
        self.assertEqual(grant["room"], "shard-2")
        wrong = self.store.consume(grant["ticket"], "breeze")
        self.assertEqual(wrong, {"wrong_room": "shard-2"})
        good = self.store.consume(grant["ticket"], "shard-2")
        self.assertTrue(good)
        self.assertEqual(good["room"], "shard-2")
        self.assertFalse(good["spectate"])
        self.assertIsNone(self.store.consume(grant["ticket"], "shard-2"))

    def test_wildcard_and_spectate_ticket(self):
        auth, token = self._account("watcher")
        request = TicketRequest(kind="player")
        wildcard = self.store.issue(auth, token, request, room=None)
        self.assertEqual(wildcard["room"], "")
        grant = self.store.consume(wildcard["ticket"], "shard-2")
        self.assertTrue(grant)
        self.assertEqual(grant["room"], "")
        watch = self.store.issue(auth, token, request, room="breeze", spectate=True)
        self.assertTrue(watch["spectate"])
        grant = self.store.consume(watch["ticket"], "breeze")
        self.assertTrue(grant["spectate"])

    def test_presence_in_process_roster_and_queue(self):
        with patch.dict(os.environ, REDIS_URL="", BAY_ROOM="breeze", BAY_CAPACITY="4"):
            presence = Presence()
            self.addCleanup(presence.close)
            presence.publish(
                dict(
                    at=100.0,
                    residents=[{}],
                    deepseek=True,
                    agents=[
                        {"driverMode": "model"},
                        {"driverMode": "rules"},
                        {"driverMode": "rules"},
                    ],
                )
            )
            rooms = presence.rooms()
            self.assertEqual(len(rooms), 1)
            self.assertEqual(rooms[0]["room"], "breeze")
            self.assertEqual(rooms[0]["online"], 1)
            self.assertEqual(rooms[0]["capacity"], 4)
            self.assertEqual(rooms[0]["status"], "open")
            self.assertEqual(rooms[0]["driver"], {"model": 1, "rules": 2})
            self.assertEqual(presence.recommend("c1", "player"), "breeze")

            qid1, pos1 = presence.queue_add("c1", "")
            self.assertEqual(pos1, 1)
            self.assertEqual(presence.queue_size(), 1)
            self.assertEqual(presence.queue_find(qid1), ("c1", ""))
            again, pos_again = presence.queue_add("c1", "")
            self.assertEqual((again, pos_again), (qid1, 1))
            self.assertEqual(presence.queue_position("c1"), 1)
            _, pos2 = presence.queue_add("c2", "")
            self.assertEqual(pos2, 2)
            self.assertEqual(presence.queue_size(), 2)
            self.assertTrue(presence.queue_pop("c1"))
            self.assertIsNone(presence.queue_find(qid1))
            self.assertEqual(presence.queue_position("c2"), 1)


if __name__ == "__main__":
    unittest.main()
