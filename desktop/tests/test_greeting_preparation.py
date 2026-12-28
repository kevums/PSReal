import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_full_access import A,frame,resident
from bridge import Companion
from engine import ConversationEngine
from full_access import World
from world_catalog import Catalog
from world_speech import WorldSpeech
import ambient_preparation as preparation
import greeting_audio

class GreetingPreparationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'game.db'
        self.world=World(self.path,Catalog())
        self.app=Companion(ConversationEngine(self.path,'http://127.0.0.1:1','qa'),None,None,None,lambda *a:None)
        self.app.world=self.world
        self.media=WorldSpeech(self.app)
        self.world.configure(enabled=1,voice=1,model=1,frequency=100)
        self.night=time.mktime((2026,12,14,3,0,0,0,0,-1))
        self.data=frame(resident(A))
        self.world.sync('save',self.data,self.night-3600)
        with self.world.db() as db:preparation.remember(db,'p','save',{A:resident(A)},self.night-3600)

    def test_night_prepares_clip_and_returns_it_on_next_visit(self):
        words='My trade keeps me on my feet.'
        with patch.object(self.media,'_model_line',return_value=words),patch.object(self.media,'synthesize',return_value=b'prepared'):
            self.assertTrue(preparation.run(self.media,self.night))
            self.assertFalse(preparation.run(self.media,self.night+60))
        with self.world.db() as db:
            who=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',('save',A)).fetchone()
            self.assertEqual(self.world.speak(db,'save',who,self.data,self.night+9000,self.world.settings(db)),words)
        fresh=WorldSpeech(self.app)
        with patch.object(fresh,'synthesize',side_effect=AssertionError('voice should already be ready')):
            response=fresh.observe(('p','P'),'save',self.data,'ON\nS '+A.encode().hex()+' '+words.encode().hex())
            self.assertEqual(fresh.audio(('p','P'),response.split()[-1]),b'prepared')
        with self.world.db() as db:db.execute('UPDATE fa_session SET seen=?',(self.night+86400-20,))
        with patch.object(self.media,'_model_line',side_effect=AssertionError('player is online')):
            self.assertFalse(preparation.run(self.media,self.night+86400))

    def test_clock_budget_and_failed_refresh(self):
        with self.world.db() as db:
            db.execute("INSERT INTO fa_warm_budget VALUES('2026-12-14',12)")
        with patch.object(self.media,'_model_line',side_effect=AssertionError('daily budget')):
            self.assertFalse(preparation.run(self.media,self.night))
        with self.world.db() as db:db.execute('DELETE FROM fa_warm_budget')
        with patch.object(self.media,'_model_line',return_value='A fresh remark.'),patch.object(self.media,'synthesize',side_effect=ValueError('unavailable')):
            with self.assertRaises(ValueError):preparation.run(self.media,self.night)
        with self.world.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM fa_line WHERE line='A fresh remark.'").fetchone())

    def test_refresh_removes_stale_context_but_preserves_edited_line(self):
        custom="The customer always counts the coins twice."
        self.world.edit_line('save',A,None,custom)
        with self.world.db() as db:
            db.execute("INSERT INTO fa_line(c,id,line,stamp,scene) VALUES(?,?,?,?,'scene-old')",
                       ('save',A,'It is raining in Balmora.',self.night-8*86400))
        self.world.configure(voice=0)
        with patch.object(self.media,'_model_line',side_effect=["I'm heading out on patrol.","A dull blade takes twice the work."]):
            self.assertTrue(preparation.run(self.media,self.night))
        lines={r['line'] for r in self.world.details('save',A)['lines']}
        self.assertTrue({custom,'A dull blade takes twice the work.'}<=lines)
        self.assertNotIn('It is raining in Balmora.',lines)

    def test_reconnect_during_recording_preserves_previous_line(self):
        def reconnect(*args):
            with self.world.db() as db:db.execute('UPDATE fa_session SET seen=?',(self.night+1,))
            return b'new audio'
        with patch.object(self.media,'_model_line',return_value="A fine bow takes time to string."),patch.object(self.media,'synthesize',side_effect=reconnect):
            self.assertFalse(preparation.run(self.media,self.night))
        with self.world.db() as db:
            self.assertIsNone(db.execute("SELECT line FROM fa_line WHERE line='A fine bow takes time to string.'").fetchone())
            self.assertEqual(db.execute('SELECT COUNT(*) FROM fa_audio').fetchone()[0],0)
        self.assertFalse(preparation.suitable("I hear you're looking for an ally.","",[]))

    def test_daytime_catchup_requires_half_hour_idle_and_caps_at_two(self):
        day=self.night+9*3600
        with self.world.db() as db:db.execute('UPDATE fa_session SET seen=?',(day-1200,))
        self.assertIsNone(preparation.claim(self.world,day))
        with self.world.db() as db:db.execute('UPDATE fa_session SET seen=?',(day-1801,))
        self.assertIsNotNone(preparation.claim(self.world,day))
        with self.world.db() as db:
            db.execute('UPDATE fa_warm SET attempt=0')
            db.execute("INSERT INTO fa_warm_budget VALUES('2026-12-14',2)")
        self.assertIsNone(preparation.claim(self.world,day))

    def test_live_draft_rotates_after_two_eligible_replays(self):
        with self.world.db() as db:
            person=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',('save',A)).fetchone()
            options=self.world.settings(db)
            scene=self.world.scene(person,self.data)
            for words in ('First saved line.','Second saved line.'):
                db.execute("INSERT INTO fa_line(c,id,line,stamp,scene) VALUES(?,?,?,1,?)",('save',A,words,scene))
            db.execute('INSERT OR REPLACE INTO fa_draft(c,id,token,line,scene) VALUES(?,?,?,?,?)',
                       ('save',A,person['token'],'Fresh draft.',scene))
            lines=[self.world.speak(db,'save',person,self.data,self.night+1000*step,options) for step in range(3)]
            self.assertEqual(set(lines[:2]),{'First saved line.','Second saved line.'})
            self.assertEqual(lines[2],'Fresh draft.')
            self.assertNotEqual(scene,self.world.scene(person,dict(self.data,cell='Balmora, Guild of Mages')))
            raw=dict(self.data);raw.pop('shelter',None)
            self.assertEqual(scene,self.world.scene(person,raw))

    def test_waveforms_evict_and_file_has_a_hard_page_limit(self):
        with self.world.db() as db:
            p=db.execute('SELECT token FROM fa_actor WHERE c=? AND id=?',('save',A)).fetchone()
            for line in ('one','two','three'):db.execute("INSERT INTO fa_line(c,id,line,stamp) VALUES('save',?,?,1)",(A,line))
        with patch.object(greeting_audio,'LIMIT',20):
            for i,line in enumerate(('one','two','three')):
                greeting_audio.retain(self.world,('p','save',A,p[0],line,'voice'),bytes([i])*9)
        with self.world.db() as db:
            greeting_audio.bank(db)
            self.assertEqual(db.execute('SELECT line FROM fa_audio ORDER BY used').fetchall()[0][0],'two')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM voicebank.waveforms').fetchone()[0],2)
            page=db.execute('PRAGMA voicebank.page_size').fetchone()[0]
            self.assertEqual(page*db.execute('PRAGMA voicebank.max_page_count').fetchone()[0],64*1024*1024)
