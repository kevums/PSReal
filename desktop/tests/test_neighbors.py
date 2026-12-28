import json
import random
import unittest

import test_local_life as fixture
import expeditions
import fieldwork
import incidents
import local_life as life

C='save'
R,Z,K=fixture.R,fixture.Z,fixture.K
INN=fixture.INN


class NeighborsTests(unittest.TestCase):
    setUp=fixture.LocalLifeTests.setUp

    def actor(self,db,who):return life.row_actor(db,C,who)

    def test_supper_friend_asks_at_known_home_and_leaves_a_traceable_message(self):
        with self.w.db() as db:
            db.execute("INSERT INTO fa_supper VALUES(?,?,?,?,?,'waiting')",(C,Z,R,INN,900))
            db.execute('INSERT INTO fa_social VALUES(?,?,?,?,?,?)',(C,*sorted((R,Z)),14,4,'friends'))
            for who,cell,pt in ((Z,INN,[40,900,-228]),(K,INN,[53,908,-226]),(R,'Secret cave',[9,8,7])):
                db.execute('INSERT OR REPLACE INTO fa_observation VALUES(?,?,?,?,?)',(C,who,cell,json.dumps(pt),30000))
            ctx=dict(cell=INN,hour=18,observed_at=30000)
            life.meal(self.w,db,C,955,ctx)
            missing=self.actor(db,R)
            q=db.execute('SELECT * FROM fa_inquiry WHERE actor=?',(Z,)).fetchone()
            self.assertEqual(q['goal'],missing['origin'])
            self.assertNotIn('Secret cave',self.actor(db,Z)['story'])
            self.assertEqual(life.question("Did anyone leave word for me?"),'message')
            word=life.chat(db,(C,K),'message')
            self.assertIn('Road Walker',word)
            self.assertIn('Inn Regular told me',life.chat(db,(C,K),'source',word))
            self.assertIn('look for',life.chat(db,(C,Z),'looking'))
            # On camera the friend cannot find a missing person by reaching the planned coordinates.
            life.inquiries(db,C,980,ctx)
            self.assertTrue(db.execute('SELECT 1 FROM fa_inquiry').fetchone())
            for who in (R,Z):
                db.execute('UPDATE fa_observation SET cell=?,pos=? WHERE c=? AND id=?',(q['goal'],q['point'],C,who))
            life.inquiries(db,C,987,ctx)
            self.assertIsNone(db.execute('SELECT 1 FROM fa_inquiry').fetchone())
            self.assertIn('I found Road Walker',life.tell(db,C,Z,'inquiry'))

    def test_unattended_order_attracts_one_local_volunteer(self):
        fixture.LocalLifeTests.off(self,5)
        with self.w.db() as db:
            d=life.dispatch(db,C)
            self.assertEqual(d['phase'],'repair')
            db.execute('UPDATE fa_delivery SET announced=0,due=3000,promised=800 WHERE c=?',(C,))
            db.execute("UPDATE fa_actor SET needs='[20,10,35]',personality=65,activity='social' WHERE id=?",(Z,))
            life.check_late_order(db,C,990,{})
            life.check_late_order(db,C,991,{})
            q=db.execute('SELECT * FROM fa_inquiry WHERE reason=?',('courier',)).fetchone()
            self.assertEqual((q['actor'],q['other']),(Z,d['courier']))
            cell,point=json.loads(d['route'])[d['leg']][:2]
            db.execute('UPDATE fa_actor SET location=?,pos=? WHERE c=? AND id=?',(cell,json.dumps(point),C,Z))
            life.inquiries(db,C,q['at']+1,{})
            self.assertLess(life.dispatch(db,C)['due'],3000)
            self.assertIn('helped tie',life.tell(db,C,Z,'inquiry'))
            self.assertEqual(life.dispatch(db,C)['helped'],0)

    def field_job(self,db):
        p=self.actor(db,R);cell=p['location'];point=json.loads(p['pos'])
        self.cat.patches[cell]=[('flora_heather_01@0.9',0,point)]
        self.assertTrue(fieldwork.begin(self.w,db,C,p,700,random.Random(3)))
        return db.execute('SELECT * FROM fa_gather').fetchone()

    def test_loaded_foraging_checks_distance_and_receipt_and_deduplicates(self):
        with self.w.db() as db:
            g=self.field_job(db);ctx=dict(cell=g['cell'],observed_at=10000)
            self.assertFalse(fieldwork.update(db,C,730,ctx))
            db.execute('INSERT INTO fa_observation VALUES(?,?,?,?,?)',(C,R,g['cell'],g['point'],10000))
            self.assertTrue(fieldwork.update(db,C,731,ctx)[0].startswith('Y '))
            fieldwork.update(db,C,732,{})
            self.assertIsNone(db.execute('SELECT 1 FROM fa_cut').fetchone())
            for _ in range(2):fieldwork.update(db,C,733,ctx,{g['token']:1})
            self.assertEqual(json.loads(self.actor(db,R)['goods'])['heather'],1)
            self.assertTrue(fieldwork.trail(db,C,g['cell'])[0].startswith('F '))
            self.assertFalse(fieldwork.begin(self.w,db,C,self.actor(db,R),740,random.Random(0)))
        self.w.reset(C,R)
        with self.w.db() as db:self.assertFalse(db.execute('SELECT 1 FROM fa_cut').fetchone())

    def test_empty_patch_and_offline_harvest(self):
        with self.w.db() as db:
            g=self.field_job(db)
            db.execute('UPDATE fa_gather SET issued=1')
            fieldwork.update(db,C,730,{}, {g['token']:0})
            self.assertNotIn('heather',json.loads(self.actor(db,R)['goods']))
            g=self.field_job(db)
            fieldwork.update(db,C,735,{})
            self.assertEqual(json.loads(self.actor(db,R)['goods'])['heather'],1)
            fieldwork.prune(db,C,735+360)
            self.assertFalse(fieldwork.trail(db,C,g['cell']))

    def expedition(self,db,minute=1000,old=True):
        self.w.sites=[self.cat.doors['shulk egg mine'],self.cat.doors['tharys ancestral tomb']]
        self.w.roads.update({'#-3,-3':[0,0,0],'#-4,-3':[0,0,0],'#-4,-4':[0,0,0]})
        if old:
            db.execute('INSERT INTO fa_kept VALUES(?,?,?)',(C,Z,3))
            expeditions.contact(db,C,Z,INN,[85,905,-227],INN,900)
            db.execute('INSERT INTO fa_lead VALUES(?,?,?,?,?,?)',(C,Z,'Tharys Ancestral Tomb','Dwemer coin',22,800))
            db.execute('INSERT INTO fa_lead VALUES(?,?,?,?,?,?)',(C,Z,'Nonexistent vault','uncut diamond',45,850))
        self.assertTrue(expeditions.begin(self.w,db,C,self.actor(db,Z),None,minute,random.Random(7)))
        return expeditions.active(db,C,Z)

    def test_trusted_invitation_remembers_a_real_place_and_leaves_without_player(self):
        with self.w.db() as db:
            trip=self.expedition(db)
            self.assertEqual(trip['site'],'Tharys Ancestral Tomb')
            self.assertIn('Last time we found Dwemer coin',life.ambient(db,C,self.actor(db,Z),0))
            reply=expeditions.converse(db,(C,Z),'route',50)
            self.assertIn('meet at '+INN,reply)
            expeditions.advance(db,C,trip,trip['due'],random.Random(7),False)
            self.assertEqual(expeditions.active(db,C,Z)['leg'],1)
            msg=life.chat(db,(C,K),'message')
            self.assertIn("have set out",msg)
            self.assertIn('Inn Regular told me',life.chat(db,(C,K),'source',msg))
            self.assertEqual(expeditions.active(db,C,Z)['joined'],0)

    def test_absent_party_cannot_claim_to_have_waited_at_the_docks(self):
        with self.w.db() as db:
            trip=self.expedition(db)
            due=trip['due']
            expeditions.advance(db,C,trip,due,random.Random(4),False,10000,INN)
            self.assertEqual(expeditions.active(db,C,Z)['leg'],0)
            expeditions.advance(db,C,expeditions.active(db,C,Z),due+61,random.Random(4),False,10000,INN)
            self.assertEqual(expeditions.active(db,C,Z)['leg'],1)
            self.assertFalse(life.learned(db,C,K,'invitation'))

    def test_party_stashes_and_reclaims_its_own_pack_once(self):
        with self.w.db() as db:
            db.execute("UPDATE fa_actor SET goods=? WHERE id=?",('{"rations":2}',Z))
            self.expedition(db)
            for _ in range(20):
                trip=expeditions.active(db,C,Z)
                expeditions.advance(db,C,trip,trip['due'],random.Random(1),False)
                bag=db.execute('SELECT * FROM fa_pack').fetchone()
                if bag:break
            self.assertEqual(json.loads(self.actor(db,Z)['goods'])['rations'],1)
            self.assertTrue(fieldwork.trail(db,C,bag['cell'],json.loads(bag['point']))[0].startswith('B '))
            for _ in range(20):
                trip=expeditions.active(db,C,Z)
                expeditions.advance(db,C,trip,trip['due'],random.Random(1),False)
                if db.execute('SELECT retrieving FROM fa_pack').fetchone()[0]:break
            trip=expeditions.active(db,C,Z)
            earned=dict(json.loads(self.actor(db,Z)['goods']))
            fieldwork.prune(db,C,bag['expires']+1)
            expeditions.advance(db,C,trip,bag['expires']+2,random.Random(1),False,12000,bag['cell'])
            self.assertEqual(json.loads(self.actor(db,Z)['goods']),earned)
            db.execute('INSERT OR REPLACE INTO fa_observation VALUES(?,?,?,?,?)',(C,Z,bag['cell'],bag['point'],12002))
            expeditions.advance(db,C,expeditions.active(db,C,Z),bag['expires']+4,random.Random(1),False,12002,bag['cell'])
            earned['rations']+=1
            self.assertEqual(json.loads(self.actor(db,Z)['goods']),earned)
            self.assertIsNone(expeditions.active(db,C,Z))
            self.assertFalse(db.execute('SELECT 1 FROM fa_pack').fetchone())

    def test_repair_minor_grudge_but_retain_serious_hostility(self):
        with self.w.db() as db:
            a,b=self.actor(db,R),self.actor(db,Z)
            incidents.record_tie(db,C,R,Z,-3,2,8,'An argument.')
            self.assertTrue(incidents.reconcile(db,C,a,b,900))
            self.assertEqual(incidents.feelings(db,C,R,Z)[2],0)
            self.assertIn('made peace',life.tell(db,C,Z,'amends'))
            self.assertFalse(incidents.reconcile(db,C,a,b,901))
            incidents.record_tie(db,C,R,Z,-40,10,45,'A serious assault.')
            self.assertFalse(incidents.reconcile(db,C,a,b,902))

    def test_late_console_receipt_survives_a_cancelled_assignment(self):
        with self.w.db() as db:
            g=self.field_job(db)
            db.execute('UPDATE fa_gather SET issued=1')
            fieldwork.update(db,C,g['expires'],{})
            self.assertIsNone(db.execute('SELECT 1 FROM fa_gather').fetchone())
            self.assertFalse(fieldwork.begin(self.w,db,C,self.actor(db,R),g['expires']+1,random.Random(1)))
            db.execute("UPDATE fa_actor SET activity='visit',story='On another errand.' WHERE id=?",(R,))
            for _ in range(2):fieldwork.update(db,C,g['expires']+2,{}, {g['token']:1})
            self.assertEqual(self.actor(db,R)['activity'],'visit')
            self.assertEqual(json.loads(self.actor(db,R)['goods'])['heather'],1)

    def test_expired_contact_can_give_way_to_a_real_transit_stop(self):
        with self.w.db() as db:
            trip=self.expedition(db)
            expeditions.stop(db,C,Z)
            self.cat.stops['balmora']=[('#-3,-3',[10,20,30],'the strider port at Balmora')]
            class StopDraw(random.Random):
                def randrange(self,*args):return 0 if args==(3,) else super().randrange(*args)
            self.assertTrue(expeditions.begin(self.w,db,C,self.actor(db,Z),None,6000,StopDraw(5)))
            trip=expeditions.active(db,C,Z)
            self.assertEqual(json.loads(trip['route'])[0],['#-3,-3',[10,20,30]])
            self.assertEqual(trip['due'],6055)
            self.assertIn('strider port',expeditions.converse(db,(C,Z),'route',60))
            self.assertIsNone(db.execute('SELECT 1 FROM fa_outreach').fetchone())

    def test_profitable_lead_still_allows_a_different_expedition(self):
        with self.w.db() as db:
            self.expedition(db)
            p=self.actor(db,Z)
            leads=db.execute('SELECT * FROM fa_lead WHERE actor=? ORDER BY value DESC',(Z,)).fetchall()
            destinations={expeditions.route(self.w,p,random.Random(seed),leads)[-1][0] for seed in range(50)}
            self.assertEqual(destinations,{'Tharys Ancestral Tomb','Shulk Egg Mine'})
