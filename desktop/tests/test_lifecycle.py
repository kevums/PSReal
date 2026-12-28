import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import lifecycle


class DeathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "fixture.sqlite"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE turns(campaign,npc,turn_id,PRIMARY KEY(campaign,turn_id));
                CREATE TABLE relationships(campaign,npc);
                CREATE TABLE action_offers(campaign,npc,turn_id);
                CREATE TABLE player_families(profile,family,campaign);
                INSERT INTO player_families VALUES('client','save','a');
            """)
            for c,n,t in [('a','npc','1'),('a','other','2'),('b','npc','3')]:
                db.execute("INSERT INTO turns VALUES(?,?,?)",(c,n,t))
                db.execute("INSERT INTO action_offers VALUES(?,?,?)",(c,n,t))
                db.execute("INSERT INTO relationships VALUES(?,?)",(c,n))

    def test_concurrent_expiry_and_late_replay(self):
        now = 50000
        lifecycle.report(self.path,'a','npc','death-2',now,now=now)
        self.assertEqual(lifecycle.expire(self.path,now=now+86399),[])
        gate = threading.Barrier(3)
        def worker(_):
            gate.wait()
            return lifecycle.expire(self.path,now=now+86400)
        with ThreadPoolExecutor(3) as pool: results = list(pool.map(worker,range(3)))
        self.assertEqual(sum(results,[]),[('a','npc')])
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(lifecycle.epoch(db,'a','npc'),'death-2')
            self.assertEqual(db.execute("SELECT turn_id FROM retired_turns").fetchall(),[('1',)])
            self.assertEqual(db.execute("SELECT count(*) FROM action_offers").fetchone(),(2,))
            self.assertEqual(db.execute("SELECT count(*) FROM player_families").fetchone(),(1,))
            db.execute("INSERT INTO turns VALUES('a','npc','fresh')")
        for event,stamp in [('death-2',now),('delayed-older',now-100)]:
            self.assertEqual(lifecycle.report(self.path,'a','npc',event,stamp,now=now+90000),[])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM turns WHERE turn_id='fresh'").fetchone(),(1,))
        with self.assertRaises(ValueError):
            lifecycle.report(self.path,'a','npc','death-2',now+1,now=now+90000)

    def test_invalid_timestamps(self):
        for stamp in [False,0,-2,1.5,10**1000,float('inf'),float('nan'),"1"]:
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                lifecycle.report(self.path,'a','npc','death',stamp,now=100)
