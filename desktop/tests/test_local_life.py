import json
import tempfile
import unittest
from pathlib import Path

from test_full_access import resident
from engine import ConversationEngine
from full_access import World
from world_catalog import Catalog
import local_life as life
import supply

M='findulain@0.1'
K='dulnea ralaal@0.2'
W='dinok@0.3'
R='road walker@0.4'
Z='inn regular@0.5'
INN='Balmora, Eight Plates'

def fixture():
    cat=Catalog()
    cat.doors={'shulk egg mine':('#-4,-4',[-30500,-27000,700],'Shulk Egg Mine',[0,0,0]),
               'tharys ancestral tomb':('#-4,-3',[-27286,-19880,1100],'Tharys Ancestral Tomb',[0,0,0]),
               INN.casefold():('#-3,-2',[-21700,-12083,800],INN,[0,0,0])}
    cat.path_nodes={'#-3,-3':[[-22749,-16847,504]],'#-3,-2':[[-21700,-12083,800]]}
    for aid,job,cell,point,guard in [(M,'Miner','#-4,-4',[-30500,-27000,700],False),(K,'Publican',INN,[38,967,-229],True),
            (W,'Miner','#-4,-4',[-30550,-27000,700],True),(R,'Scout','#-4,-3',[-27250,-19880,1100],False),
            (Z,'Regular',INN,[80,900,-230],False)]:
        p=dict(resident(aid,guard),job=job,cell=cell,pos=point,stock=[('gold_001',100)])
        cat.people[aid]=p;cat.places[cell.casefold()]=dict(cell=cell,name=cell,region='balmora',kind='tavern' if cell==INN else 'outdoors',pos=point)
    return cat

class LocalLifeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'players.db'
        self.engine=ConversationEngine(self.path,'http://127.0.0.1:1','qa')
        self.cat=fixture();self.w=World(self.path,self.cat)
        self.w.configure(enabled=1,offline=1,offline_rate=4,incidents=0,model=0,social=0,popup=0,voice=0,pace=360)
        self.frame=dict(cell='Far away',minute=600,actors=[],hour=10)
        self.w.sync('save',self.frame,10000)
        with self.w.db() as db:
            db.execute("UPDATE fa_actor SET due=2147483645 WHERE activity!='delivery'")
            # Exercise the missed-load branch with a reproducible accident draw.
            batch=next(f'{n:016x}' for n in range(1000) if supply.fraction(f'{n:016x}',1,'footing')<.01)
            db.execute('UPDATE fa_delivery SET batch=?',(batch,))
    def talk(self,aid,text,turn):return self.engine.reply('save',dict(id=aid,name=aid,disposition=65),text,turn)
    def off(self,n):
        for t in range(1,n+1):self.w.advance_offline(10000+240*t)
    def state(self):
        with self.w.db() as db:return life.dispatch(db,'save')
    def test_unattended_restart_conserves_stock_and_pays_once(self):
        self.off(5);self.assertEqual(self.state()['phase'],'repair')
        with self.w.db() as db:
            self.assertEqual(json.loads(life.row_actor(db,'save',M)['goods'])[life.EGG],10)
        self.w=World(self.path,self.cat)
        for t in range(6,21):self.w.advance_offline(10000+240*t)
        self.assertEqual(self.state()['phase'],'delivered')
        self.assertIn('10 small kwama eggs',self.talk(M,'Where is the shipment?','end'))
        with self.w.db() as db:
            m=life.row_actor(db,'save',M)
            self.assertNotIn(life.EGG,json.loads(m['goods']))
            self.assertEqual(m['purse'],120)
            self.assertIsNone(db.execute('SELECT * FROM fa_pay').fetchone())
            self.assertEqual(db.execute('SELECT credit FROM fa_manifest WHERE actor=?',(K,)).fetchone()[0],10)
        self.assertEqual(self.state()['leg'],4)
    def test_courier_follows_the_publican_away_from_the_counter(self):
        self.off(4)
        with self.w.db() as db:
            legs=json.loads(self.state()['route'])
            life.send_to(db,'save',self.state(),legs,4,900)
            db.execute("UPDATE fa_delivery SET leg=3 WHERE c='save'")
        counter=legs[-1][1]
        receiver=[counter[0]+600,counter[1],counter[2]]
        actors=[dict(self.cat.people[M],cell=INN,pos=counter),dict(self.cat.people[K],cell=INN,pos=receiver)]
        frame=dict(self.frame,cell=INN,player_pos=counter,minute=1200,actors=actors)
        self.w.sync('save',frame,12200)
        d=self.state()
        self.assertEqual(d['phase'],'travel')
        new_stop=json.loads(d['route'])[-1][1]
        self.assertLessEqual(abs(new_stop[0]-receiver[0]),66)
        # The publican walks back toward the stationary carrier before they reach the old target.
        actors[1]=dict(actors[1],pos=[counter[0]+195,counter[1],counter[2]])
        self.w.sync('save',frame,12206)
        self.assertEqual(self.state()['phase'],'delivered')
    def test_waiting_for_actual_courier_and_following_the_last_sighting(self):
        self.off(4);d=self.state();legs=json.loads(d['route']);tomb=legs[1]
        self.assertIn('Tharys',self.talk(R,'Where is the egg courier?','first'))
        self.assertIn('myself',self.talk(R,'How do you know?','source'))
        self.assertNotIn("basket had come apart",self.talk(Z,'Where is the egg courier?','unknown'))
        start=dict(self.cat.people[M],cell=tomb[0],pos=tomb[1])
        msg=dict(self.frame,cell=tomb[0],player_pos=tomb[1],minute=990,actors=[start])
        self.w.sync('save',msg,12000);self.w.sync('save',dict(msg,minute=1120),12005)
        self.assertEqual(self.state()['leg'],1)
        with self.w.db() as db:self.assertEqual(life.direction(db,'save',self.state(),tomb[0],[])[0],tomb[0])
        waypoint=legs[2]
        self.w.sync('save',dict(msg,cell=waypoint[0],player_pos=waypoint[1],actors=[dict(start,pos=waypoint[1])]),12011)
        self.assertEqual(self.state()['leg'],2)
        with self.w.db() as db:self.assertIsNone(life.direction(db,'save',self.state(),tomb[0],[]))
    def test_help_reward_loss_replay_and_reset(self):
        self.off(4);d=self.state()
        self.assertIn('Twelve gold',self.talk(M,'Can I join you?','escort'))
        self.assertEqual(self.talk(M,'Can I join you?','escort'),self.talk(M,'Can I join you?','escort'))
        with self.w.db() as db:
            epoch=db.execute('SELECT epoch FROM fa_manifest WHERE actor=?',(M,)).fetchone()[0]
            for i in range(2):life.account_losses(db,'save',{epoch:2})
            life.wire(db,'save',life.dispatch(db,'save'),'#-4,-3',{M:True})
        for t in range(5,30):
            self.w.advance_offline(10000+240*t)
            if self.state()['phase']=='delivered':break
        self.assertEqual(self.state()['quantity'],8)
        with self.w.db() as db:
            self.assertIsNone(db.execute('SELECT total FROM fa_pay').fetchone())
            for i in range(2):life.wire(db,'save',life.dispatch(db,'save'),INN,{M:True})
            self.assertEqual(db.execute('SELECT total FROM fa_pay').fetchone()[0],12)
            self.assertEqual(db.execute('SELECT kept FROM fa_kept WHERE actor=?',(M,)).fetchone()[0],1)
        self.w.reset('save',M)
        with self.w.db() as db:self.assertIsNone(life.dispatch(db,'save'))
        self.w.configure(enabled=0)
        with self.w.db() as db:
            for table in life.TABLES:self.assertEqual(db.execute('SELECT count(*) FROM '+table).fetchone()[0],0)
    def test_news_moves_with_the_teller_and_supper_is_attended(self):
        self.off(4)
        with self.w.db() as db:
            life.spread(db,'save',1200,{})
            self.assertLess(life.learned(db,'save',Z)['leg'],1)
            db.execute('UPDATE fa_actor SET location=?,pos=? WHERE id=?',(INN,'[90,905,-229]',R))
            for t in range(1210,1240,5):life.spread(db,'save',t,{})
            self.assertIn('Road Walker',life.tell(db,'save',Z))
            for aid in (R,Z):
                for day in (0,1):life.regular(db,'save',aid,INN,day,self.cat)
            a,b=sorted((R,Z));db.execute('INSERT INTO fa_social VALUES(?,?,?,?,?,?)',('save',a,b,20,4,'friends'))
            life.meal(self.w,db,'save',2000,{'hour':17})
            self.assertIn('p.m.',life.reminder(db,'save',Z))
            at=db.execute('SELECT at FROM fa_supper').fetchone()[0]
            life.meal(self.w,db,'save',at,{'hour':18})
            self.assertIn('met Road Walker for supper',life.reminder(db,'save',Z))
            self.assertEqual(life.seatmate(db,'save',Z,INN),(R,10))
            life.meal(self.w,db,'save',at+100,{'hour':21})
            self.assertEqual(life.reminder(db,'save',Z),'')

    def test_source_stays_attached_to_the_account_that_was_spoken(self):
        self.off(4)
        old=self.talk(R,'What happened to the courier?','old')
        self.assertIn('basket',old)
        with self.w.db() as db:
            life.note(db,'save','eggs',R,9,900,K,K,'I received the eggs at Eight Plates.')
        self.assertIn('myself',self.talk(R,'Who told you?','old-source'))
        newer=self.talk(R,'Any word on the courier?','new')
        self.assertIn('Dulnea Ralaal told me',newer)
        self.assertIn('Dulnea Ralaal told me',self.talk(R,'How do you know?','new-source'))
    def test_supper_no_show_uses_real_position_and_leaves_word(self):
        with self.w.db() as db:
            db.execute("INSERT INTO fa_supper VALUES(?,?,?,?,?,'promised')",('save',R,Z,INN,900))
            for who,cell,pt in [(R,INN,[0,0,0]),(Z,'Far away',[0,0,0])]:
                db.execute('INSERT OR REPLACE INTO fa_observation VALUES(?,?,?,?,?)',('save',who,cell,json.dumps(pt),30000))
            life.meal(self.w,db,'save',940,dict(cell=INN,hour=18,observed_at=30000))
            self.assertEqual(db.execute('SELECT phase FROM fa_supper').fetchone()[0],'waiting')
            self.assertIn('kept a seat',life.tell(db,'save',R,'supper'))
            self.assertFalse(life.tell(db,'save',Z,'supper'))
    def test_an_unseen_witness_cannot_claim_a_loaded_encounter(self):
        self.off(4)
        with self.w.db() as db:
            d=life.dispatch(db,'save');legs=json.loads(d['route']);cell,pt,_=legs[1]
            db.execute('DELETE FROM fa_news WHERE actor=?',(R,))
            db.execute('INSERT OR REPLACE INTO fa_observation VALUES(?,?,?,?,?)',('save',R,cell,json.dumps(pt),100))
            ctx=dict(cell=cell,observed_at=100,courier_witnesses=[])
            life.evidence(db,'save',d,legs,1,800,ctx)
            self.assertIsNone(life.learned(db,'save',R))
            ctx['courier_witnesses']=[R];life.evidence(db,'save',d,legs,1,801,ctx)
            self.assertIn('basket',life.tell(db,'save',R))
    def test_invitation_acceptance_expires_after_three_minutes(self):
        with self.w.db() as db:
            db.execute('INSERT INTO fa_line(c,id,stamp,line) VALUES(?,?,?,?)',('save',M,400,'Come with me. Your share would be 20 gold.'))
            self.assertEqual(life.accepts_invitation(db,'save',M,"I'm in.",'',420),'join')
            self.assertIsNone(life.accepts_invitation(db,'save',M,"I'm in.",'',800))
            self.assertIsNone(life.accepts_invitation(db,'save',M,"No thanks.",'',420))

    def test_stock_funds_and_worker_availability_can_each_prevent_a_job(self):
        with self.w.db() as db:
            life.erase(db,'save',M)
            for field,value in [('goods',json.dumps({life.EGG:30})),('purse',2),('needs','[30,98,30]')]:
                with self.subTest(field=field):
                    db.execute('SAVEPOINT condition')
                    who=M if field=='needs' else K
                    db.execute(f'UPDATE fa_actor SET {field}=? WHERE id=?',(value,who))
                    life.begin(self.w,db,'save',800,{})
                    self.assertIsNone(life.dispatch(db,'save'))
                    db.execute('ROLLBACK TO condition');db.execute('RELEASE condition')
            life.begin(self.w,db,'save',800,{})
            self.assertEqual(life.dispatch(db,'save')['keeper'],K)

    def test_night_can_delay_an_intact_load_without_a_spill(self):
        with self.w.db() as db:
            batch=next(f'{n:016x}' for n in range(1000) if all(supply.fraction(f'{n:016x}',i,'footing')>.8 for i in (1,2)))
            db.execute('UPDATE fa_delivery SET batch=?',(batch,))
            for t in range(610,710,5):life.progress(self.w,db,'save',t,dict(shelter=True,weather=0))
            d=life.dispatch(db,'save')
            self.assertEqual((d['phase'],d['quantity']),('shelter',12))
            self.assertIn('nightfall',life.row_actor(db,'save',M)['story'])
            for t in range(710,900,5):life.progress(self.w,db,'save',t,{})
            self.assertEqual((life.dispatch(db,'save')['phase'],life.dispatch(db,'save')['quantity']),('delivered',12))

    def test_completed_shop_still_has_goods_and_memory_after_courier_returns(self):
        self.off(20)
        with self.w.db() as db:
            clock=life.dispatch(db,'save')['due']
            life.progress(self.w,db,'save',clock,{})
            life.progress(self.w,db,'save',clock+160,{})
            self.assertIsNone(life.dispatch(db,'save'))
            self.assertTrue(any(l.startswith('E 1 ') for l in life.wire(db,'save',None,INN,{K:True})))
            self.assertIn('earlier run',life.chat(db,('save',K),'eggs'))

    def test_the_next_order_can_arrive_without_another_spill(self):
        self.off(20)
        with self.w.db() as db:
            day=life.dispatch(db,'save')['due']+1
            life.progress(self.w,db,'save',day,{})
            life.progress(self.w,db,'save',day+151,{})
            self.assertIsNone(life.dispatch(db,'save'))
            db.execute("UPDATE fa_actor SET goods='{}' WHERE id=?",(K,))
            life.progress(self.w,db,'save',day+160,{})
            d=life.dispatch(db,'save')
            self.assertEqual(d['phase'],'collect')
            batch=next(f'{n:016x}' for n in range(1000) if supply.fraction(f'{n:016x}',1,'footing')>.8)
            db.execute('UPDATE fa_delivery SET batch=?',(batch,))
            life.progress(self.w,db,'save',day+180,{})
            life.progress(self.w,db,'save',day+210,{})
            self.assertEqual(life.dispatch(db,'save')['phase'],'travel')
            self.assertFalse(any(x.startswith('T ') for x in life.wire(db,'save',life.dispatch(db,'save'),'#-4,-3',{})))
