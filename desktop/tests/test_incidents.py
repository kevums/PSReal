"""Resident incident decisions, visible-game receipts, custody and save isolation."""
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import incidents
from full_access import World
from world_catalog import Catalog


class ResidentIncidents(unittest.TestCase):
    ids=['lira@0.1', 'ralyn@0.2', 'voryn@0.3', 'guard@0.4', 'shipmaster@0.5']
    cell='#1,1'

    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        cat=Catalog()
        self.people=[dict(id=actor,name=actor.split('@')[0].title(),cell=self.cell,pos=[i*20,10,0],
                          race='Dunmer',job=job,personality=50,guard=i>=3,near=True,faction='')
                     for i,(actor,job) in enumerate(zip(self.ids,['Thief','Commoner','Rogue','Guard','Shipmaster']))]
        cat.people={p['id']:p for p in self.people}
        cat.prisons={'fort':([11,10,0],'Fort, Prison',[0,50,0]),'far':([90000,0,0],'Far Fort',[0,1,0])}
        self.path=Path(directory.name)/'world.db'
        self.world=World(self.path,cat)
        self.world.configure(enabled=1,social=100,risk=100,detection=100,model=0,popup=0,voice=0)
        self.frame=dict(minute=700,hour=12,cell=self.cell,actors=self.people,marks={},incidents=1)
        self.world.sync('c',self.frame,10000)
        with self.world.db() as db:db.execute("UPDATE fa_actor SET purse=100,due=100000")
        self.opts=self.world.settings()

    def actor(self,db,i):
        return db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',('c',self.ids[i])).fetchone()

    def start(self,db,kind='theft',group=True,seed=1,period='night'):
        opts=dict(self.opts,social=100 if group else 0)
        self.assertTrue(incidents.begin(db,'c',self.actor(db,0),kind,700,opts,random.Random(seed),period,self.actor(db,1)))
        return db.execute('SELECT * FROM fa_case ORDER BY n DESC LIMIT 1').fetchone()

    def test_planned_and_opportunistic_thefts_day_and_night(self):
        seen=set()
        with self.world.db() as db:
            for i in range(16):
                k=self.start(db,group=i%2==0,seed=i,period='night' if i%2==0 else 'day')
                seen.add(k['planned'])
                self.assertEqual('partner' in incidents.cast(db,k['n']),i%2==0)
                self.assertIn('night' if i%2==0 else 'day',incidents.history(db,'c',self.ids[0])[0]['detail'])
                if k['planned']:
                    incidents.tick(self.world,db,'c',k['due'],{},self.opts)
                    self.assertEqual(db.execute('SELECT phase FROM fa_case WHERE n=?',(k['n'],)).fetchone()[0],'take')
                incidents.close(db,k['n'],850,'Fixture','Finished.')
        self.assertEqual(seen,{0,1})

    def test_visible_theft_waits_for_eligible_client_receipt_across_restart(self):
        with self.world.db() as db:
            k=self.start(db)
            db.execute("UPDATE fa_case SET phase='take',amount=9,due=700 WHERE n=?",(k['n'],))
        self.world.configure(detection=0)
        old=self.world.sync('c',dict(self.frame,incidents=0),10002)
        self.assertNotIn('\nI ',old)
        incomplete=self.world.sync('c',dict(self.frame,actors=self.people[:2]),10004)
        self.assertNotIn('\nI ',incomplete)
        first=self.world.sync('c',self.frame,10006)
        cmd=next(l for l in first.splitlines() if l.startswith('I '))
        self.world=World(self.path,self.world.catalog)
        with self.world.db() as db:
            incidents.tick(self.world,db,'c',701,{},self.opts)
            self.assertEqual(self.actor(db,1)['purse'],100)
        self.assertIn(cmd,self.world.sync('c',self.frame,10008))
        # Forged/out-of-range and stale receipts cannot debit the victim.
        self.world.sync('c',dict(self.frame,receipts={k['nonce']:10}),10010)
        for t in [10012,10014]:self.world.sync('c',dict(self.frame,receipts={k['nonce']:9}),t)
        with self.world.db() as db:
            self.assertEqual([self.actor(db,i)['purse'] for i in range(3)],[105,91,104])
            self.assertEqual([e['source'] for e in incidents.history(db,'c',self.ids[1])].count('In game'),1)

    def test_each_accomplice_faces_own_penalty_and_returns_from_real_jurisdiction(self):
        with self.world.db() as db:
            k=self.start(db)
            db.execute("UPDATE fa_case SET phase='take',amount=8,due=700 WHERE n=?",(k['n'],))
            db.execute("UPDATE fa_actor SET purse=0 WHERE id=?",(self.ids[2],))
            opts=dict(self.opts,risk=0)
            # This roll accepts a charge and selects a fine if affordable.
            with patch.object(random.Random,'randrange',return_value=50):
                for minute in range(700,730):incidents.tick(self.world,db,'c',minute,{},opts)
            self.assertEqual(self.actor(db,0)['purse'],100+4-29)
            self.assertEqual(self.actor(db,3)['purse'],129)
            jail=db.execute('SELECT * FROM fa_custody').fetchone()
            self.assertEqual((jail['actor'],jail['jail']),(self.ids[2],'Fort, Prison'))
            self.assertEqual(self.actor(db,2)['location'],'Fort, Prison')
            self.assertTrue(incidents.hold(db,'c',self.actor(db,2),jail['until_minute']-1))
            self.assertEqual(self.actor(db,2)['activity'],'jailed')
        # The console sighting establishes where to fetch the original NPC after release.
        self.world.sync('c',dict(self.frame,cell='Fort, Prison',actors=[self.people[2]]),10003)
        with self.world.db() as db:
            self.assertTrue(incidents.hold(db,'c',self.actor(db,2),jail['until_minute']))
            self.assertEqual((self.actor(db,2)['location'],self.actor(db,2)['activity']),(self.cell,'released'))
            self.assertGreater(incidents.feelings(db,'c',self.ids[1],self.ids[0])[2],0)
            self.assertEqual(incidents.feelings(db,'c',self.ids[0],self.ids[1])[2],0)
            self.assertFalse(db.execute('SELECT 1 FROM fa_cast WHERE active').fetchone())
        # A released prisoner can be summoned from the jail when the player visits home.
        result=self.world.sync('c',dict(self.frame,actors=[]),10120)
        self.assertIn('P '+self.ids[2].encode().hex(),result)
        self.assertIn('Fort, Prison'.encode().hex(),result)

    def test_resisting_arrest_and_implicating_partner_have_separate_memories(self):
        with self.world.db() as db:
            k=self.start(db)
            db.execute("UPDATE fa_case SET phase='take',due=700")
            with patch.object(random.Random,'randrange',return_value=0):
                for minute in range(700,725):incidents.tick(self.world,db,'c',minute,{},self.opts)
            journal=incidents.history(db,'c',self.ids[0],40)
            self.assertEqual(sum('resisted arrest' in e['detail'] for e in journal),2)
            self.assertTrue(any('implicated' in e['detail'] for e in journal))
            self.assertLess(incidents.feelings(db,'c',self.ids[0],self.ids[2])[0],0)
            self.assertGreater(incidents.feelings(db,'c',self.ids[3],self.ids[0])[2],0)

    def test_dispute_can_end_with_a_fight_or_a_mediated_reconciliation(self):
        with self.world.db() as db:
            # A witnessed theft and a lasting grievance give the victim a concrete cause.
            previous=self.start(db,'theft',group=False)
            db.execute("UPDATE fa_cast SET actor=? WHERE n=? AND role='lead'",('temporary',previous['n']))
            db.execute("UPDATE fa_cast SET actor=? WHERE n=? AND role='target'",(self.ids[0],previous['n']))
            db.execute("UPDATE fa_cast SET actor=? WHERE n=? AND role='lead'",(self.ids[1],previous['n']))
            incidents.close(db,previous['n'],680,'Simulated','Lira recognized the theft and raised the alarm.')
            incidents.remember(db,'c',self.ids[0],self.ids[1],-25,0,40,'I caught them taking my gold.')
            for roll,expected in [(0,'started fighting'),(99,'settled their dispute')]:
                k=self.start(db,'dispute')
                with patch.object(random.Random,'randrange',return_value=roll):
                    incidents.tick(self.world,db,'c',701,{},self.opts)
                    incidents.tick(self.world,db,'c',702,{},self.opts)
                detail=incidents.history(db,'c',self.ids[0])[0]['detail']
                self.assertIn(expected,detail)
                if roll==0:
                    fear=incidents.feelings(db,'c',self.ids[1],self.ids[0])[1]
                    self.assertGreater(fear,0)
                else:
                    self.assertIn('helped',detail)
                    self.assertLess(incidents.feelings(db,'c',self.ids[1],self.ids[0])[1],fear)

    def test_cases_exclude_protected_committed_or_dead_actors_and_reset(self):
        with self.world.db() as db:
            self.assertFalse(incidents.begin(db,'c',self.actor(db,3),'theft',700,self.opts,random.Random(),'day'))
            self.assertFalse(incidents.begin(db,'c',self.actor(db,0),'dispute',700,self.opts,random.Random(),'day',self.actor(db,4)))
            k=self.start(db)
            self.assertFalse(incidents.begin(db,'c',self.actor(db,2),'theft',700,self.opts,random.Random(),'day'))
            db.execute('UPDATE fa_actor SET due=2147483647 WHERE id=?',(self.ids[1],))
            incidents.tick(self.world,db,'c',k['due'],{},self.opts)
            self.assertEqual(incidents.history(db,'c',self.ids[0])[0]['source'],'Interrupted')
        self.world.reset('c',self.ids[0])
        self.assertEqual(self.world.details('c',self.ids[1])['events'],[])
        self.world.configure(enabled=0)
        with self.world.db() as db:
            for name in incidents.TABLES:self.assertEqual(db.execute('SELECT count(*) FROM '+name).fetchone()[0],0)

    def test_pending_visible_case_expires_without_claiming_a_fight(self):
        with self.world.db() as db:
            k=self.start(db,'dispute',False)
            db.execute("UPDATE fa_case SET phase='fight',issued=1,deadline=725,due=701")
            incidents.tick(self.world,db,'c',726,{},self.opts)
            event=incidents.history(db,'c',self.ids[0])[0]
            self.assertEqual(event['source'],'Interrupted')
            self.assertEqual(self.actor(db,0)['purse'],100)


    def test_bystander_report_and_npc_dialogue_recall(self):
        from engine import _recall
        with self.world.db() as db:
            self.start(db,group=False)
            db.execute("UPDATE fa_case SET phase='take',due=700")
            with patch.object(random.Random,'randrange',return_value=0):
                incidents.tick(self.world,db,'c',700,{},self.opts)
                incidents.tick(self.world,db,'c',701,{},self.opts)
            self.assertGreater(incidents.feelings(db,'c',self.ids[1],self.ids[2])[0],0)
            self.assertTrue(any('backed up' in e['detail'] for e in incidents.history(db,'c',self.ids[2])))
            day=dict(incidents=incidents.history(db,'c',self.ids[1]),ties=incidents.ties(db,'c',self.ids[1]))
            self.assertIn('backed up',_recall(dict(your_day=day),'Were you robbed?',[]))
            line=_recall(dict(your_day=day),'Do you trust Lira?',[])
            self.assertIn("don't trust",line)
            self.assertIn("forgiven",line)

    def test_fine_shortfall_and_interrupted_or_unavailable_arrest(self):
        with self.world.db() as db:
            k=self.start(db,group=False)
            db.execute("INSERT INTO fa_cast VALUES(?,?,?,'guard',1)",(k['n'],'c',self.ids[3]))
            db.execute("UPDATE fa_case SET phase='fine',jail='Fort, Prison',jpos='[0,50,0]',due=700,issued=1")
            # The real inventory could be poorer than its estimated offscreen purse.
            incidents.tick(self.world,db,'c',700,{},self.opts,{},dict(receipts={k['nonce']:0}))
            self.assertEqual(db.execute('SELECT phase FROM fa_case').fetchone()[0],'jail')
            self.assertEqual(self.actor(db,3)['purse'],100)
            incidents.tick(self.world,db,'c',701,{},dict(self.opts,incidents=0))
            self.assertEqual(incidents.history(db,'c',self.ids[0])[0]['source'],'Interrupted')
            self.assertFalse(db.execute('SELECT 1 FROM fa_custody').fetchone())


    def test_irritation_or_bad_reputation_alone_cannot_start_combat(self):
        with self.world.db() as db:
            incidents.remember(db,'c',self.ids[0],self.ids[1],-60,0,65,'We disagree.')
            case=self.start(db,'dispute')
            with patch.object(random.Random,'randrange',return_value=0):
                incidents.tick(self.world,db,'c',701,{},self.opts)
                self.assertEqual(db.execute('SELECT phase FROM fa_case WHERE n=?',(case['n'],)).fetchone()[0],'peace')
                db.execute("UPDATE fa_case SET phase='fight',issued=0")
                incidents.tick(self.world,db,'c',702,{},self.opts)
                self.assertEqual(db.execute('SELECT phase FROM fa_case WHERE n=?',(case['n'],)).fetchone()[0],'peace')

    def test_watch_memories_require_a_witness_and_are_scoped_to_save(self):
        import town_watch
        a,b=self.ids[:2]
        entries=[['270.1',a,b,'Ralyn','Balmora','arrived',''],['270.2',a,b,'Ralyn','Balmora','departed','']]
        for t in (10006,10008):self.world.sync('c',dict(self.frame,watch=entries),t)
        self.assertEqual(len(self.world.details('c',a)['watch']),2)
        self.assertFalse(self.world.details('c',b)['watch'])
        self.assertEqual(town_watch.answer(self.world.details('c',a)['watch'],'Who came to town?'),'I saw Ralyn enter Balmora.')
        self.assertEqual(town_watch.answer(self.world.details('c',a)['watch'],'Who left?'),'I saw Ralyn leave Balmora.')
        with self.world.db() as db:
            self.assertFalse(town_watch.statements(db,'other',a))
        self.world.reset('c',b)
        self.world.sync('c',dict(self.frame,watch=entries),10012)
        self.assertFalse(self.world.details('c',a)['watch'])
