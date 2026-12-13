"""Crash boundaries, partner identity and atomic settlement on SQLite."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from backend.common import catalog
from backend.models import Command, Join
from backend.recovery import Recovery
from backend.store import ProfileStore, users, characters
from backend.world import World


class RecoveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World(catalog())

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = ProfileStore(Path(temp.name) / "game.sqlite3")
        self.addCleanup(self.store.engine.dispose)
        with self.store.engine.begin() as db:
            db.execute(
                users.insert().values(
                    id="u", username="local", hash="unused", created=1
                )
            )
            for name in ("Kai", "Pip"):
                db.execute(
                    characters.insert().values(
                        id=name, owner="u", created=1, payload="{}"
                    )
                )
        self.reset()

    def reset(self):
        self.world.residents.clear()
        self.sync = Recovery(self.world, self.store)

    def join(self, name):
        p = self.world.join(Join(type="join", kind="player", id=name, name=name))
        p.character = name
        self.sync.restore(p, self.store.load_progress(name))
        return p

    def save(self):
        return asyncio.run(self.sync.flush(force=True))

    def act(self, p, op, **fields):
        self.world.actions.act(p, Command(type=op, **fields), time.monotonic())

    def arrive(self):
        now = time.monotonic()
        for i in range(130):
            self.world.tick(now + i / 10, 0.1)

    def test_checkpoint_cold_start_and_manual_cancel(self):
        p = self.join("Kai")
        self.act(p, "navigate", x=-8, z=4)
        self.world.tick(time.monotonic(), 0.1)
        self.assertTrue(p.activity.route)
        self.assertTrue(self.save())
        self.reset()
        q = self.join("Kai")
        self.assertEqual((p.x, p.z), (q.x, q.z))
        self.assertEqual(q.activity.route[-1], (-8, 4))
        self.act(q, "cancel")
        self.assertTrue(self.save())
        self.reset()
        self.assertFalse(self.join("Kai").activity.route)

    def test_two_player_recovery_and_atomic_claim(self):
        p, q = self.join("Kai"), self.join("Pip")
        self.act(p, "meet", partner=q.uid, place="cafe")
        self.act(q, "meet", partner=p.uid, place="cafe")
        task = p.activity.meeting.task
        self.sync.pause(q)
        self.assertTrue(self.save())
        self.sync.remove(q)
        self.assertTrue(p.activity.pending)
        q = self.join("Pip")
        self.assertIs(p.activity.meeting, q.activity.meeting)
        self.arrive()
        self.assertTrue(p.activity.meeting.ready)
        self.assertTrue(self.save())
        # Recreate connections in the opposite order, with entirely new socket ids.
        self.reset()
        q, p = self.join("Pip"), self.join("Kai")
        self.assertEqual(q.activity.meeting.task, task)
        self.assertTrue(p.activity.meeting.ready)
        self.act(q, "interact", place="cafe", task=task, request="claim")
        records = {r.character: self.sync.record(r, time.monotonic()) for r in (p, q)}
        broken = {
            **records,
            "Pip": {
                **records["Pip"],
                "award": {"task": None, "place": "cafe", "created": 1},
            },
        }
        with self.assertRaises(IntegrityError):
            self.store.save_progress(broken)
        self.assertEqual(self.store.load_progress("Kai")["stamps"], 0)
        self.assertTrue(self.store.load_progress("Kai")["meeting"]["ready"])
        self.assertTrue(self.save())
        # Retrying the actual SQL transaction must also leave the balance untouched.
        self.assertEqual(self.store.save_progress(records), {"Pip": 1, "Kai": 1})
        self.reset()
        for name in ("Kai", "Pip"):
            r = self.join(name)
            self.act(r, "interact", place="cafe", task=task, request="again")
            self.assertEqual(r.activity.stamps, 1)
            self.assertEqual(
                sum("赴约成功" in e["text"] for e in r.activity.history), 1
            )
            self.assertIsNone(r.activity.meeting)

    def test_restore_accepted_meeting_when_someone_crosses_the_entrance(self):
        player = self.join("Kai")
        self.act(player, "meet", place="mailbox2")
        task = player.activity.meeting.task
        self.assertTrue(self.save())
        self.reset()
        passer = self.join("Pip")
        spot = self.world.actions.nav.places["mailbox2"]
        passer.x, passer.z = spot["x"] - 0.69, spot["z"] + 0.15
        passer.activity.route = [(spot["x"] + 2, spot["z"])]
        restored = self.join("Kai")
        self.assertEqual(restored.activity.meeting.task, task)

    def test_delegated_reward_retries_after_failure(self):
        p = self.join("Kai")
        self.act(p, "delegate", place="cafe")
        self.assertTrue(self.save())
        self.reset()
        p = self.join("Kai")
        self.assertEqual(p.activity.control, "helper")
        self.arrive()
        with (
            self.assertLogs(level="ERROR"),
            patch.object(self.store, "save_progress", side_effect=SQLAlchemyError()),
        ):
            self.assertFalse(self.save())
        self.assertEqual(p.activity.stamps, 0)
        self.assertTrue(self.save())
        self.assertEqual(p.activity.stamps, 1)
        self.reset()
        q = self.join("Kai")
        self.assertEqual(q.activity.stamps, 1)
        self.assertEqual(q.activity.control, "manual")
        self.assertEqual(len(self.world.residents), 1)

    def test_remote_authority_not_restored(self):
        p = self.join("Kai")
        self.act(p, "allow")
        self.assertTrue(self.save())
        self.reset()
        q = self.join("Kai")
        self.assertEqual(q.activity.control, "manual")
        self.assertIsNone(q.activity.remote)

    def test_dialogue_memory_and_admin_trace(self):
        p = self.join("Kai")
        npc = self.world.life.npcs["Mia"]
        p.x, p.z = npc["x"], npc["z"]
        self.act(p, "talk", npc="Mia", choice="coffee")
        self.assertIn("初次见面", p.activity.notice)
        self.assertTrue(self.save())
        self.reset()
        q = self.join("Kai")
        self.act(q, "talk", npc="Mia", choice="mail")
        self.assertIn("记得你爱聊咖啡", q.activity.notice)
        self.assertEqual(q.activity.memory["Mia"]["suggestion"], "mailbox2")
        self.assertTrue(self.save())
        with self.store.engine.connect() as db:
            from backend.store import life_events

            rows = db.execute(life_events.select()).all()
            self.assertEqual(len(rows), 2)
            self.assertTrue(any("聊咖啡 → 聊旅行" in row.detail for row in rows))
        self.assertFalse(self.join("Pip").activity.memory)
