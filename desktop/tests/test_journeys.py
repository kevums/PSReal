import json
import http.client
import math
import threading
import tempfile
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import engine
import journeys
import local_life
import openings
from roads import PENDING, Roads
from bridge import BridgeServer, Companion
from full_access import World
from world_catalog import Catalog

A='arella@0.12'
B='taran@0.14'
C='hero'
STREET='#0,0'


def person(a=A,cell=STREET,point=(250,300,100),**kw):
    return dict(id=a,name=a.split('@')[0].title(),cell=cell,pos=point,race='Dunmer',
                faction='',job='scout',near=True,guard=False,disposition=70,**kw)


class LiveTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file=Path(temp.name)/'world.db'
        self.ai=engine.ConversationEngine(self.file,'http://127.0.0.1:1','dummy')
        cat=self.cat=Catalog()
        cat.people={k:person(k) for k in (A,B)}
        for name,cell,pt in [('Inn',STREET,(2200,400,100)),('Shop',STREET,(1000,400,100)),('Other Inn','#1,0',(9900,100,100))]:
            cat.doors[name.lower()]=(cell,pt,name,(80,70,50))
            cat.exits[name.lower()]=(cell,(pt[0]-120,pt[1],100))
            cat.places[name.lower()]=dict(cell=name,region=cell,pos=(80,70,50),name=name,kind='shop' if name=='Shop' else 'tavern')
            cat.path_nodes[name.lower()]=[(480,120,50),(310,20,50)]
        cat.places[STREET]=dict(cell=STREET,region=STREET,pos=(80,70,50),name='Test',kind='outdoors')
        cat.carriers['strider','#1,0']=[(STREET,(700,400,100),(8700,200,100),'master@0.7',STREET)]
        cat.path_nodes['#1,0']=[(9050,500,100)]
        self.w=World(self.file,cat)
        self.w.configure(enabled=1,model=0,voice=0,incidents=0,social=0,frequency=100)
        self.now=time.time()
        self.send([],0)
        with self.w.db() as db:
            db.execute("UPDATE fa_actor SET due=3000,purse=10,goods='{}'")

    def send(self,people,n=1,cell=STREET):
        result=self.w.sync(C,dict(cell=cell,place='Town',minute=600+n,actors=people,journeys=1,marks={},speech_busy=True),self.now+n)
        return [s.split() for s in result.splitlines() if s.startswith('P ')]

    def plan(self,kind='visit',cell='Inn',point=(80,70,50),pending=False):
        with self.w.db() as db:
            db.execute("UPDATE fa_actor SET activity=?,location=?,pos=?,step=25,due=601 WHERE id=?",(kind,cell,json.dumps(point),A))
            if pending:
                journeys.save(db,C,local_life.row_actor(db,C,A),STREET,[250,300,100],self.now,600,'going',{'pending':True})

    def test_no_visit_credit_at_the_door_or_in_transit(self):
        self.plan('buy','Shop',pending=True)
        self.assertEqual(self.send([person()])[0][-1],'walk')
        self.assertEqual(self.send([person(point=(895,400,100))],7)[0][-1],'door')
        self.assertEqual(self.w.details(C,A)['person']['purse'],10)
        self.assertEqual(self.send([person(cell='Shop',point=(80,70,50))],10,'Shop')[0][-1],'act')
        self.assertEqual(self.w.details(C,A)['person']['purse'],10)
        for n in (12,15):
            self.send([person(cell='Shop',point=(310,20,50),arrived=25)],n,'Shop')
        self.assertEqual(self.w.details(C,A)['person']['purse'],7)
        self.assertEqual(json.loads(self.w.details(C,A)['person']['goods']),{'rations':1})

    def test_transit_requires_operator_then_clear_landing(self):
        self.plan('strider','#1,0',(8700,200,100),True)
        self.assertEqual(self.send([person()])[0][-1],'walk')
        at=person(point=(620,400,100))
        self.assertEqual(self.send([at],2)[0][-1],'board')
        self.assertEqual(self.send([dict(at,boarding=25)],5)[0][-1],'board')
        self.assertEqual(self.send([dict(at,boarding=25)],12)[0][-1],'ride')
        order=self.send([person(cell='#1,0',point=(8700,200,100))],14,'#1,0')[0]
        self.assertEqual([float(v) for v in order[5:8]],[9050,500,100])
        self.send([person(cell='#1,0',point=(9050,500,100),arrived=25)],16,'#1,0')
        self.assertEqual(self.w.details(C,A)['person']['purse'],6)
        self.assertLessEqual(self.w.details(C,A)['person']['due'],622)

    def test_two_residents_cross_edge_and_remain_managed(self):
        self.plan('visit','Other Inn')
        with self.w.db() as db:
            db.execute("UPDATE fa_actor SET activity='social',location='Inn',step=3 WHERE id=?",(B,))
        self.assertEqual(len(self.send([person(point=(8000,150,100)),person(B)])),2)
        orders=self.send([person(cell='#1,0',point=(8400,150,100),motion='travel'),person(B)],6)
        self.assertEqual(len(orders),2)
        self.assertEqual(self.w.details(C,A)['observed']['state'],'traveling')
        self.assertEqual(self.w.details(C,A)['observed']['cell'],'#1,0')
        self.assertEqual(self.w.details(C,A)['person']['step'],25)

    def test_missing_operator_does_not_take_money_or_strand_a_passenger(self):
        self.cat.places['#1,0']=dict(name='Riverside',region='riverside',cell='#1,0',pos=(9000,500,100),kind='outdoors')
        self.plan('strider','#1,0',(8700,200,100),True)
        at=person(point=(620,400,100))
        order=self.send([at],1)[0]
        self.assertEqual(order[12],'board')
        self.assertEqual(bytes.fromhex(order[13]).decode(),'Riverside')
        self.assertIn('Riverside',self.w.details(C,A)['journey'])
        self.assertIn('Riverside',self.ai.reply(C,person(),'Where are you headed?', 'riding'))
        for n in range(3,41,3):
            self.send([at],n)
        person_state=self.w.details(C,A)['person']
        self.assertEqual((person_state['purse'],person_state['activity']),(10,'rest'))

    def test_platform_uses_lower_stair_or_arrival_direction_without_a_grid(self):
        pos=[-21323,-18235,1183]
        cell='#-3,-3'
        stair=(-21294,-17770,864)
        self.cat.roads.paths[-3,-3]={stair:set(),(-21286,-18155,1085):set()}
        self.cat.arrival_yaw[cell,tuple(pos)]=0.0
        self.assertEqual(journeys.leave_platform(self.cat,cell,pos,A,0),stair)
        self.cat.roads.paths.clear()
        goal=journeys.leave_platform(self.cat,cell,pos,A,0)
        self.assertEqual(journeys.exterior(goal),cell)
        self.assertGreater(goal[1]-pos[1],300)

    def test_new_town_without_an_inn_can_be_a_walking_destination(self):
        self.cat.places['#4,1']=dict(name='New Village',region='village',cell='#4,1',pos=(35000,8500,100),kind='outdoors')
        self.cat.stops['village']=[('#4,1',(35000,8500,100),'Pier')]
        self.cat.path_nodes['#4,1']=[(35001,8500,100),(36000,8500,100)]
        dest=next(v for v in journeys.walking_venues(self.cat) if v['cell']=='#4,1')
        self.assertEqual(dest['pos'],(36000,8500,100))

    def test_background_route_reuses_result_and_avoids_the_roof(self):
        roads=Roads(background=True)
        roads.tiles[0,0]=(b'\0\0\x80A'+bytes(4228),bytes([1])*256)
        roads.paths[0,0]={(2050,2048,600):set(),(2280,2048,134):set()}
        self.assertEqual(roads.walkway((2048,2048,128),()),(2280,2048,134))
        a,b=(500,600,128),(7350,1830,128)
        self.assertIs(roads.request(a,b),PENDING)
        deadline=time.monotonic()+4
        while (route:=roads.request(a,b,watched=True)) is PENDING and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertIsNot(route,PENDING)
        self.assertTrue(route)
        self.assertIs(roads.request(a,b),route)

    def test_wilderness_with_no_prior_visits(self):
        # Synthetic flat handoff across three unvisited cells, no observations.
        for i in range(4):
            self.cat.roads.tiles[i,0]=(b'\0\0\x80A'+bytes(4228),bytes([1])*256)
        self.cat.exits['other inn']=('#3,0',(26000,100,128))
        with self.w.db() as db:
            before=local_life.row_actor(db,C,A)
            ctx=dict(journeys=True,shelter=False)
            with patch('random.Random.choices',return_value=['visit']),patch.object(self.w,'destination',return_value=('Other Inn',[80,70,50])):
                self.w.step(db,C,before,600,ctx,self.w.settings(db))
            self.assertFalse(db.execute('SELECT 1 FROM fa_observation').fetchone())
            journeys.advance(self.w,db,C,650,ctx,self.now)
            row=db.execute('SELECT cell,phase FROM fa_journey WHERE id=?',(A,)).fetchone()
            self.assertEqual(tuple(row),('#1,0','road'))
        order=self.send([],52,'#1,0')[0]
        self.assertEqual(order[-1],'arrival')
        self.assertEqual(bytes.fromhex(order[4]).decode(),'#1,0')

    def offer(self):
        with self.w.db() as db:
            db.execute("INSERT INTO fa_trip VALUES(?,?,?,?,?,?,0,?,0,?,0)",(C,A,B,'Test Egg Mine','From Town','[]',700,31))
            db.execute("INSERT INTO fa_departure VALUES(?,?,?,?)",(C,A,'the docks',700))
            p=local_life.row_actor(db,C,A)
            words=local_life.ambient(db,C,p,self.now)
            openings.issue(db,C,p,words,self.now)
            self.assertIsNone(openings.current(db,(C,A)))
            self.assertFalse(openings.confirm(db,C,B,words))
            self.assertFalse(openings.confirm(db,C,A,'something else'))
            self.assertTrue(openings.confirm(db,C,A,words))
            return words

    def test_exact_line_enters_dialogue_and_yes_applies_31_once(self):
        words=self.offer()
        self.assertIn('31 gold',words)
        self.assertEqual(self.ai.open_relationship(C,person(),True)['greeting'],words)
        q=self.ai.reply(C,person(),'What about the egg mine? How much did you offer?', 'street-1')
        self.assertIn('31 gold',q)
        self.assertIn('Test Egg Mine',q)
        answer=self.ai.reply(C,person(),'Yes, count me in.', 'dialogue-2')
        self.assertIn('31 gold',answer)
        self.assertIn('Test Egg Mine',answer)
        self.assertEqual(answer,self.ai.reply(C,person(),'Yes, count me in.', 'dialogue-2'))
        with self.w.db() as db:
            self.assertEqual(db.execute('SELECT joined FROM fa_trip').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT count(*) FROM turns').fetchone()[0],2)

    def test_outdoor_voice_reply_and_dialogue_share_a_verified_offer_over_http(self):
        class StandIn:
            def transcribe(self,audio):
                if audio!=b'voice-in':raise ValueError('unexpected recording')
                return "Yes, I'll go with you."
            def synthesize(self,npc,words):
                return b'voice-out '+words.encode()
        self.w.configure(voice=1,speech_rate=100)
        app=Companion(self.ai,StandIn(),lambda key,family:C if family=='save' else 'elsewhere',
                      lambda key:('local','Local'),lambda *_:None)
        app.world=self.w
        server=BridgeServer(('127.0.0.1',0),app)
        server.model_ready=lambda:False
        thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':0.01})
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        def api(path,body=None,expect=200):
            conn=http.client.HTTPConnection(*server.server_address,timeout=4)
            try:
                headers={'Accept':'text/plain','X-PSReal-Key':'123456','Content-Type':'audio/wav' if isinstance(body,bytes) else 'application/json'}
                conn.request('GET' if body is None else 'POST','/v1/'+path,json.dumps(body) if isinstance(body,dict) else body,headers)
                res=conn.getresponse()
                data=res.read()
                self.assertEqual(res.status,expect,data)
                return data
            finally:
                conn.close()
        words=self.offer()
        with self.w.db() as db:
            db.execute("DELETE FROM fa_opening")
            openings.issue(db,C,local_life.row_actor(db,C,A),words,self.now)
            db.execute('INSERT INTO fa_line(c,id,stamp,line) VALUES(?,?,?,?)',(C,A,self.now,words))
            self.assertIsNone(local_life.accepts_invitation(db,C,A,"Yes.",'',self.now))
        speaker=person()
        speaker.update(disposition=12)
        who=dict(player_id='save',npc=speaker)
        api('turn',dict(who,text='Yes.',turn_id='street-early'),503)
        self.assertEqual(api('heard',dict(player_id='other',id=A,line=words)),b'OLD')
        self.assertEqual(api('heard',dict(player_id='save',id=A,line=words)),b'OK')
        self.assertIn(words.encode(),api('relationship',dict(who,recognition=True)))
        text=api('transcribe',b'voice-in').decode()
        turn=dict(who,text=text,turn_id='street-offer')
        reply=api('turn',turn)
        self.assertIn(b'31 gold',reply)
        self.assertEqual(reply,api('turn',turn))
        with patch('world_speech.system_voice',return_value=b'system-voice') as render:
            self.assertEqual(api('audio/street-offer'),b'system-voice')
            render.assert_called_once_with(reply.decode())
        self.w.configure(voice=2)
        follow=api('turn',dict(who,text='How much?',turn_id='dialogue-followup'))
        self.assertIn(b'Test Egg Mine',follow)
        self.assertEqual(api('audio/dialogue-followup'),b'voice-out '+follow)
        with self.w.db() as db:
            self.assertEqual(db.execute('SELECT joined FROM fa_trip').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT count(*) FROM turns').fetchone()[0],2)

    def test_an_offer_is_not_accepted_by_asking_a_question_or_declining(self):
        self.offer()
        with self.w.db() as db:
            opening=openings.current(db,(C,A))
            self.assertNotEqual(openings.response(opening,'Why should I come with you?'),'join')
            self.assertNotEqual(openings.response(opening,"I won't join you."),'join')
            self.assertFalse(openings.response(opening,'Where is the guild hall?'))
        self.ai.reply(C,person(),'No thanks.', 'decline')
        self.ai.reply(C,person(),'Yes.', 'after')
        with self.w.db() as db:
            self.assertFalse(db.execute('SELECT joined FROM fa_trip').fetchone()[0])

    def test_an_expired_offer_cannot_join_a_new_trip(self):
        self.offer()
        with self.w.db() as db:
            db.execute("UPDATE fa_trip SET site='Different Cave',wage=42")
        answer=self.ai.reply(C,person(),'Yeah.', 'accept')
        self.assertIn('Test Egg Mine',answer)
        with self.w.db() as db:
            self.assertFalse(db.execute('SELECT joined FROM fa_trip').fetchone()[0])
        self.w.reset(C,A)
        with self.w.db() as db:self.assertIsNone(openings.current(db,(C,A)))

    def test_a_remark_has_the_right_speaker_and_reaches_model_context(self):
        with self.w.db() as db:
            line='I lost a ring at the docks.'
            openings.issue(db,C,local_life.row_actor(db,C,A),line,self.now)
            openings.confirm(db,C,A,line)
            messages,_,_=engine._messages(db,(C,A),person(),'What color was it?')
            self.assertIn(line,messages[-1]['content'])
            self.assertIsNone(openings.current(db,(C,B)))
            self.assertIsNone(openings.current(db,('new save',A)))
        self.assertIn(line,self.ai.reply(C,person(),'What did you just say?', 'recall'))

    def test_unheard_new_remark_does_not_replace_the_last_heard_offer(self):
        words=self.offer()
        with self.w.db() as db:
            opening=openings.current(db,(C,A))
            openings.issue(db,C,local_life.row_actor(db,C,A),'A different day.',self.now)
            self.assertEqual(openings.current(db,(C,A))['line'],words)
            self.assertTrue(openings.confirm(db,C,A,words))
            self.assertEqual(openings.current(db,(C,A))['stamp'],opening['stamp'])
            self.assertTrue(openings.confirm(db,C,A,'A different day.'))
            self.assertEqual(openings.current(db,(C,A))['line'],'A different day.')
            self.assertIsNone(openings.current(db,(C,A),self.now+1000))

if __name__=='__main__':
    unittest.main()
