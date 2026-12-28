import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import ConversationEngine
import lifecycle


class DeathDeadlineTests(unittest.TestCase):
    def test_full_day_survives_restart_and_old_notice_does_not_clear_new_meeting(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "players.sqlite3"
            engine = ConversationEngine(path, "http://127.0.0.1:1", "unused")
            engine._generate = lambda *_: ("Well met.", "", "", "unchanged")
            actor = {"id": "guard", "disposition": 72}
            for campaign, speaker in (("first", actor), ("second", actor), ("first", {"id":"other"})):
                engine.reply(campaign, speaker, "My name is Loris.", speaker["id"])
            observed = 2_000_000_000
            self.assertEqual(lifecycle.report(path, "first", "guard", "death-1", observed, now=observed), [])
            self.assertEqual(lifecycle.expire(path, now=observed + 86_399), [])
            # A second engine instance opens the same database after the first host session.
            engine = ConversationEngine(path, "http://127.0.0.1:1", "unused")
            self.assertEqual(engine.relationship("first", "guard")["psreal_disposition"], 72)
            self.assertEqual(lifecycle.expire(path, now=observed + 86_400), [("first", "guard")])
            self.assertEqual(engine.open_relationship("first", dict(actor, disposition=31))["psreal_disposition"], 31)
            self.assertEqual(engine.relationship("second", "guard")["psreal_disposition"], 72)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT campaign,npc FROM turns ORDER BY campaign,npc").fetchall(),
                                 [("first","other"), ("second","guard")])
            engine._generate = lambda *_: ("Greetings, traveler.", "", "", "unchanged")
            engine.reply("first", actor, "My name is Nalin.", "new-life")
            self.assertEqual(lifecycle.report(path, "first", "guard", "death-1", observed, now=observed + 90_000), [])
            self.assertTrue(engine.valid_turn("first", "guard", "new-life"))
            self.assertFalse(engine.valid_turn("first", "guard", "guard"))
