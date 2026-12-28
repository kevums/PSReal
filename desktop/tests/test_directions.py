import json
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import directions
import expeditions
import journeys
import test_journeys as live
from roads import Roads


class PlayerDirections(unittest.TestCase):
    setUp = live.LiveTests.setUp
    send = live.LiveTests.send

    def move(self,n,actor,player,others=(),**kw):
        data=dict(cell=actor['cell'],place='Town',minute=600+n,actors=[actor,*others],
                  journeys=1,step_aside=1,expedition_pace=1,player_pos=player,marks={},speech_busy=True)
        data.update(kw)
        return [s.split() for s in self.w.sync(live.C,data,self.now+n).splitlines()
                if s.startswith(('P ','M '))]

    def trip(self):
        with self.w.db() as db:
            route=json.dumps([[live.STREET,[250,300,100]],[live.STREET,[4300,700,100]],['Test Egg Mine',[320,250,100]]])
            db.execute("INSERT INTO fa_trip VALUES(?,?,?,?,?,?,1,?,1,33,0)",
                       (live.C,live.A,live.B,'Test Egg Mine','From Town',route,3000))
            db.execute("UPDATE fa_actor SET activity='trail',step=97,pos='[4300,700,100]'")
        return route

    def test_stuck_command_overrides_hire_and_waits_for_player(self):
        route=self.trip()
        phrase='You are stuck. We are trying to get to the mine. Follow me.'
        answer=self.ai.reply(live.C,live.person(),phrase,'rescue')
        self.assertIn("I'll follow you",answer)
        self.assertEqual(self.move(2,live.person(),[300,300,100])[0][-1],'wait')
        self.assertIn("I'll follow you",self.ai.reply(live.C,live.person(),phrase,'rescue'))
        self.move(3,live.person(),[500,300,100])
        # The leader still needs to round the corner. Do not aim at the latest fix.
        order=self.move(4,live.person(),[500,800,100])[0]
        self.assertEqual(list(map(float,order[5:8])),[500,300,100])
        self.assertEqual(order[-1],'walk')
        with self.w.db() as db:
            self.assertEqual(tuple(db.execute('SELECT route,leg,joined,wage,earned FROM fa_trip').fetchone()),(route,1,1,33,0))
            self.assertFalse(db.execute('SELECT * FROM action_offers').fetchone())
            self.assertFalse(db.execute('SELECT * FROM fa_pay').fetchone())
        self.assertIn("lead again",self.ai.reply(live.C,live.person(),'You take the lead','back'))
        with self.w.db() as db:
            self.assertFalse(db.execute('SELECT * FROM fa_guide').fetchone())

    def test_party_pace_is_explicit_and_works_while_guiding(self):
        with self.w.db() as db:
            self.assertIsNone(directions.intent(db,(live.C,live.A),'Can we run?'))
        self.trip()
        self.assertIn("can't change pace",self.ai.reply(live.C,live.person(),'Run!','old'))
        peer=live.person(live.B,point=(320,50,100))
        self.move(1,live.person(),[490,300,100],[peer])
        with self.w.db() as db:
            for phrase in ('Can we move faster?', 'Run', 'Can we run?', 'Can we walk faster?', 'Pick up the pace.'):
                self.assertEqual(directions.intent(db,(live.C,live.B),phrase),'run')
            for phrase in ("Don't run!",'She said run','What if we run?','You run a shop?'):
                self.assertIsNone(directions.intent(db,(live.C,live.A),phrase))
        self.assertIn("Let's run",self.ai.reply(live.C,peer,'Can we move faster?','fast'))
        self.assertIn("follow you",self.ai.reply(live.C,live.person(),"You're stuck",'guide'))
        self.assertEqual([o[12] for o in self.move(2,live.person(),[700,300,100],[peer])],['run','run'])
        self.assertIn("walk",self.ai.reply(live.C,peer,'Slow down','slower'))
        self.assertEqual([o[12] for o in self.move(3,live.person(),[700,300,100],[peer])],['walk','walk'])
        self.ai.reply(live.C,peer,'Leave the expedition','quit')
        with self.w.db() as db:
            self.assertFalse(db.execute('SELECT * FROM fa_pace').fetchone())

    def port(self,kind):
        self.trip()
        self.cat.places['#1,0']=dict(name='Sadrith Mora',cell='#1,0',region='#1,0',kind='outdoors',pos=(9100,200,100))
        self.cat.people['master@0.7']=dict(live.person('master@0.7'),name='Captain Mira')
        self.cat.carriers[kind,'#1,0']=self.cat.carriers.pop(('strider','#1,0'))
        with self.w.db() as db:
            route=json.loads(db.execute("SELECT route FROM fa_trip").fetchone()[0])
            route[1]=['#1,0',[11500,200,100]]
            db.execute("UPDATE fa_trip SET route=?,partner='' ",(json.dumps(route),))
            db.execute("UPDATE fa_actor SET location='#1,0',pos='[11500,200,100]'")
        self.move(1,live.person(),[430,430,100])

    def test_strider_board_wait_land_and_resume_trail(self):
        self.port('strider')
        reply=self.ai.reply(live.C,live.person(),'Could we take a silt strider?','ride')
        self.assertIn("silt strider to Sadrith Mora",reply)
        self.assertIn("Captain Mira",reply)
        at=live.person(point=(610,400,100))
        order=self.move(2,at,[600,310,100])[0]
        self.assertEqual(order[8:13],['strider','97',b'master@0.7'.hex(),'0','board'])
        self.assertEqual(bytes.fromhex(order[13]).decode(),'Sadrith Mora')
        self.assertEqual(self.move(3,at,[600,310,100])[0][12],'board')
        self.assertEqual(self.move(4,dict(at,boarding=97),[600,310,100])[0][12],'board')
        order=self.move(11,dict(at,boarding=97),[600,310,100])[0]
        self.assertEqual(order[12],'ride')
        self.assertEqual(list(map(float,order[5:8])),[8700,200,100])
        with self.w.db() as db:
            db.execute('UPDATE fa_trip SET due=0')
            db.execute('UPDATE fa_actor SET due=0 WHERE id=?',(live.A,))
        self.move(40,live.person(live.B),[600,310,100])
        landing=live.person(cell='#1,0',point=(8700,200,100))
        order=self.move(45,landing,[8620,100,100])[0]
        self.assertEqual(list(map(float,order[5:8])),[9050,500,100])
        order=self.move(47,dict(landing,pos=[9050,500,100]),[8620,100,100])[0]
        self.assertEqual(order[8],'trail')
        with self.w.db() as db:
            self.assertFalse(db.execute('SELECT 1 FROM fa_passenger').fetchone())
            self.assertEqual(tuple(db.execute("SELECT leg,joined,wage,earned FROM fa_trip").fetchone()),(1,1,33,0))
            self.assertEqual(db.execute("SELECT purse FROM fa_actor WHERE id=?",(live.A,)).fetchone()[0],6)
            self.assertFalse(db.execute("SELECT * FROM fa_pay").fetchone())

    def test_only_useful_services_and_cancel_or_failed_boarding(self):
        self.now-=4
        self.port('boat')
        self.assertIn('shortens',self.ai.reply(live.C,live.person(),'Can we use a strider?','no'))
        self.assertIn('boat to',self.ai.reply(live.C,live.person(),'Can we use a boat or silt strider?','either'))
        at=live.person(point=(610,400,100))
        self.assertEqual(self.move(2,at,[600,310,100])[0][12],'board')
        self.assertIn("walk",self.ai.reply(live.C,at,'Go on foot','cancel'))
        self.assertNotEqual(self.move(3,at,[600,310,100])[0][12],'board')
        self.assertIn("boat to",self.ai.reply(live.C,at,'Take a boat','boat'))
        self.move(4,at,[600,310,100])
        self.assertEqual(self.move(43,at,[600,310,100])[0][8],'trail')
        with self.w.db() as db:
            self.assertFalse(db.execute('SELECT 1 FROM fa_passenger').fetchone())
            self.assertEqual(tuple(db.execute('SELECT activity,step,purse FROM fa_actor WHERE id=?',(live.A,)).fetchone()),('trail',97,10))

    def test_boat_can_replace_a_disconnected_leg_only_after_landing(self):
        self.port('boat')
        self.cat.roads.request=lambda *a,**kw: None
        with self.w.db() as db:
            route=json.loads(db.execute("SELECT route FROM fa_trip").fetchone()[0])
            route.insert(1,['#0,1',[350,9200,100]])
            db.execute('UPDATE fa_trip SET route=?',(json.dumps(route),))
            db.execute("UPDATE fa_actor SET location='#0,1',pos='[350,9200,100]'")
        at=live.person(point=(610,400,100))
        self.move(1,at,[600,310,100])
        self.assertIn("boat to",self.ai.reply(live.C,at,'Can we take a boat?','boat'))
        self.move(2,at,[600,310,100])
        self.move(3,dict(at,boarding=97),[600,310,100])
        self.assertEqual(self.move(11,dict(at,boarding=97),[600,310,100])[0][12],'ride')
        with self.w.db() as db:
            self.assertEqual(json.loads(db.execute("SELECT route FROM fa_trip").fetchone()[0]),route)
        self.move(21,live.person(cell='#1,0',point=(8700,200,100)),[8800,300,100])
        order=self.move(23,live.person(cell='#1,0',point=(9050,500,100)),[8800,300,100])[0]
        self.assertEqual(order[8:10],['trail','97'])
        self.assertEqual(list(map(float,order[5:8])),[11500,200,100])
        with self.w.db() as db:
            self.assertEqual(json.loads(db.execute("SELECT route FROM fa_trip").fetchone()[0]),[route[0],*route[-2:]])

    def test_one_missing_observation_does_not_move_a_joined_traveler_to_camp(self):
        self.trip()
        self.move(1,live.person(),[300,300,100])
        self.assertFalse(any(o[1]==live.A.encode().hex() for o in self.send([live.person(live.B)],2)))

    def test_saved_camp_does_not_strand_real_party_outside(self):
        route=self.trip()
        with self.w.db() as db:
            db.execute("UPDATE fa_actor SET activity='rest',due=570")
            db.execute("UPDATE fa_trip SET due=570")
            db.execute("INSERT INTO fa_halt VALUES(?,?)",(live.C,live.A))
        self.move(1,live.person(),[460,340,100])
        self.assertIn("I'll follow you",self.ai.reply(live.C,live.person(),"You're stuck, follow me",'catch'))
        with self.w.db() as db:
            self.assertEqual(tuple(db.execute("SELECT route,leg,wage,earned FROM fa_trip").fetchone()),(route,1,33,0))
            self.assertEqual(db.execute("SELECT count(*) FROM fa_halt").fetchone()[0],1)
            self.assertFalse(db.execute("SELECT * FROM fa_pay").fetchone())
            actor=db.execute("SELECT * FROM fa_actor WHERE id=?",(live.A,)).fetchone()
            self.assertEqual(actor['activity'],'trail')
            self.w.step(db,live.C,actor,900,dict(journeys=True,shelter=True),self.w.settings(db))
            self.assertEqual(db.execute("SELECT leg FROM fa_trip").fetchone()[0],1)

    def test_search_can_resume_approach_only_on_exterior_evidence(self):
        self.trip()
        with self.w.db() as db:
            db.execute("UPDATE fa_trip SET leg=2")
            db.execute("UPDATE fa_actor SET activity='search'")
            for fix in ({},{live.A:live.person(cell='Test Egg Mine')},{live.A:live.person(point=(4300,710,100))}):
                expeditions.recover_approach(db,live.C,fix,600)
                self.assertEqual(db.execute('SELECT leg FROM fa_trip').fetchone()[0],2)
            expeditions.recover_approach(db,live.C,{live.A:live.person()},601)
            self.assertEqual(db.execute('SELECT leg FROM fa_trip').fetchone()[0],1)

    def test_guide_is_scoped_to_joined_mission_and_expires_when_leaving(self):
        utterance="How about you just follow me to the mine? It looks like you're stuck behind some rocks."
        with self.w.db() as db:
            self.assertIsNone(directions.intent(db,(live.C,live.A),utterance))
        self.trip()
        with self.w.db() as db:
            for words in (utterance,"You're stuck.",'Follow me','Let me lead'):
                self.assertEqual(directions.intent(db,(live.C,live.A),words),'guide')
            for words in ("Don't follow me.","She said follow me.","Can I join your party?"):
                self.assertIsNone(directions.intent(db,(live.C,live.A),words))
            self.assertIsNone(directions.intent(db,('another',live.A),'Follow me'))
        self.ai.reply(live.C,live.person(),utterance,'here')
        self.ai.reply(live.C,live.person(),'Leave the expedition','bye')
        with self.w.db() as db:
            self.assertFalse(db.execute('SELECT * FROM fa_guide').fetchone())

    def test_guidance_ends_at_the_approach_without_early_payment(self):
        self.trip()
        self.ai.reply(live.C,live.person(),'Let me show you the way','lead')
        self.move(1,live.person(point=(4200,700,100)),[4300,700,100])
        with self.w.db() as db:
            self.assertFalse(db.execute('SELECT * FROM fa_guide WHERE id=?',(live.A,)).fetchone())
            self.assertFalse(expeditions.witness(db,live.C,live.STREET,{live.A:True}))
            db.execute("UPDATE fa_trip SET leg=2")
            for _ in range(2):
                self.assertTrue(expeditions.witness(db,live.C,'Test Egg Mine',{live.A:True}).endswith(' 33'))

    def test_aside_avoids_bystander_and_retries_other_side(self):
        actor=dict(live.person(),guard=True)
        self.move(1,actor,[100,300,100])
        reply=self.ai.reply(live.C,actor,'Can you move out of the way I need to go forward behind you?','move1')
        self.assertIn('step aside',reply)
        self.assertFalse(self.move(2,dict(actor,speaking=True),[100,300,100]))
        order=self.move(3,actor,[100,300,100])[0]
        self.assertEqual(order[0],'M')
        self.assertEqual(float(order[3]),250)
        self.assertEqual(abs(float(order[4])-300),170)
        self.assertEqual(self.move(4,actor,[100,300,100])[0],order)
        other=self.move(9,actor,[100,300,100])[0]
        self.assertEqual(float(other[4])+float(order[4]),600)
        arrived=dict(actor,pos=list(map(float,other[3:])))
        self.assertFalse(self.move(10,arrived,[100,300,100]))
        self.assertFalse(self.move(11,arrived,[100,300,100]))
        self.ai.reply(live.C,actor,"Hey, you're like slightly in my way. Can you move out of the way?",'move2')
        blocked=live.person(live.B,point=list(map(float,order[3:])))
        self.assertEqual(self.move(12,actor,[100,300,100],[blocked])[0],other)
        with self.w.db() as db:
            self.assertEqual(db.execute('SELECT guard FROM fa_actor WHERE id=?',(live.A,)).fetchone()[0],1)
            self.assertIsNone(directions.intent(db,(live.C,live.A),"Don't move out of the way."))

    def test_unavailable_or_distant_actor_is_not_moved(self):
        who=live.person()
        self.assertIn("can't",self.ai.reply(live.C,who,'Let me pass','old-console'))
        self.move(1,who,[150,300,100])
        self.ai.reply(live.C,who,'Step aside','clear')
        self.assertFalse(any(o[0]=='M' for o in self.move(3,who,[3000,300,100])))
        self.assertFalse(any(o[0]=='M' for o in self.move(4,who,[150,300,100])))


class GameMissions(unittest.TestCase):
    setUp = live.LiveTests.setUp
    send = live.LiveTests.send

    def tick(self,n,kind='escort',serial=43,point=(250,300,100),player=(240,130,100),
             goal=(3800,300,100),cell=live.STREET,**changes):
        member=dict(id=live.A,serial=serial,kind=kind,cell=cell,pos=point,goal=goal)
        member.update(changes)
        data=dict(cell=cell,place='Town',minute=600+n,actors=[],missions=[member],journeys=1,
                  step_aside=1,expedition_pace=1,player_pos=player,marks={},speech_busy=True)
        orders=[s.split() for s in self.w.sync(live.C,data,self.now+n-20).splitlines() if s.startswith('Q ')]
        self.assertEqual(len(orders),1)
        return orders[0]

    def test_native_escort_follows_path_and_preserves_quest_end(self):
        self.cat.roads.request=lambda *a,**kw:[[750,810,100],[1900,750,100]]
        self.assertEqual(self.tick(1)[4:9],['-1','walk','750.00','810.00','100.00'])
        self.assertIn("run",self.ai.reply(live.C,live.person(),'Can we run?','run'))
        self.assertEqual(self.tick(2)[4:6],['1','walk'])
        self.assertIn("follow",self.ai.reply(live.C,live.person(),"You're stuck, follow me",'guide'))
        self.assertEqual(self.tick(3,player=(550,290,100))[4:9],['1','guide','550.00','290.00','100.00'])
        self.assertEqual(self.tick(4,player=(540,680,100))[6:9],['550.00','290.00','100.00'])
        self.ai.reply(live.C,live.person(),'You take the lead','back')
        self.assertEqual(self.tick(5,point=(3650,300,100))[4:6],['1','native'])
        self.assertEqual(self.tick(6,serial=44)[4:6],['-1','walk'])
        with self.w.db() as db:
            self.assertFalse(db.execute("SELECT * FROM fa_trip").fetchone())
            self.assertFalse(db.execute("SELECT * FROM fa_pay").fetchone())
            self.assertFalse(db.execute("SELECT * FROM action_offers").fetchone())

    def test_follower_keeps_vanilla_transport_and_hire_dismissal(self):
        self.tick(1,'follow',goal=None)
        self.assertIn('fare',self.ai.reply(live.C,live.person(),'Use the boat','ride'))
        self.ai.reply(live.C,live.person(),'Move faster','run')
        self.assertEqual(self.tick(2,'follow',goal=None)[4:6],['1','native'])
        self.ai.reply(live.C,live.person(),'Slow down','slow')
        self.assertEqual(self.tick(3,'follow',goal=None)[4:6],['0','native'])
        with self.w.db() as db:
            self.assertIsNone(directions.intent(db,(live.C,live.A),'Stop following me'))
        self.ai.reply(live.C,live.person(),'Let me through','pass')
        self.now+=16
        self.assertEqual(self.tick(4,'follow',goal=None)[5],'aside')
        self.send([],5)
        with self.w.db() as db:
            self.assertIsNone(directions.intent(db,(live.C,live.A),'Run'))

    def test_following_actor_has_time_to_let_the_player_pass(self):
        self.now+=18
        self.tick(1,'follow',goal=None)
        self.ai.reply(live.C,live.person(),'Step aside','aside')
        step=self.tick(2,'follow',goal=None)
        side=tuple(map(float,step[6:9]))
        self.assertEqual(self.tick(5,'follow',goal=None,point=side)[5],'wait')
        self.assertEqual(self.tick(14,'follow',goal=None,point=side)[5],'wait')
        self.assertEqual(self.tick(18,'follow',goal=None,point=side)[5],'native')

    def test_escort_uses_real_ticket_without_adding_a_resident_journey(self):
        self.cat.places['#1,0']=dict(name='Balmora',cell='#1,0',region='#1,0',kind='outdoors',pos=(9100,200,100))
        goal=(11500,200,100)
        self.tick(1,goal=goal)
        self.assertIn('Balmora',self.ai.reply(live.C,live.person(),'Take a silt strider','ride'))
        self.assertEqual(self.tick(2,point=(610,400,100),goal=goal)[5],'board')
        self.assertEqual(self.tick(3,point=(610,400,100),goal=goal,boarding=43)[5],'board')
        ride=self.tick(10,point=(610,400,100),goal=goal,boarding=43)
        self.assertEqual(ride[5:12],['ride','8700.00','200.00','100.00',b'#1,0'.hex(),'strider',b'master@0.7'.hex()])
        self.assertEqual(self.tick(12,point=(8700,200,100),cell='#1,0',goal=goal)[5],'walk')
        self.assertEqual(self.tick(13,point=(9050,500,100),cell='#1,0',goal=goal)[5],'native')
        with self.w.db() as db:
            self.assertFalse(db.execute("SELECT * FROM fa_journey").fetchone())
            self.assertFalse(db.execute("SELECT * FROM fa_passenger").fetchone())


class TerrainTests(unittest.TestCase):
    def setUp(self):
        self.r=Roads()
        self.r.tiles[0,0]=(b'\0\0\x80A'+bytes(4228),bytes([0])*256)

    def test_local_route_avoids_large_rock_including_smoothed_edges(self):
        start,goal=(2304,3072,128),(3840,3072,128)
        self.r.rocks.place((3072,3072,128,0,0,0),1,[(-360,360)]*3)
        state={}
        cat=type('Catalog',(),{'roads':self.r})()
        _,target,mode=journeys.aim(cat,'#0,0',start,'#0,0',goal,state)
        self.assertEqual(mode,'walk')
        self.assertNotEqual(target,goal)
        path=[start,*state['path'],goal]
        for a,b in zip(path,path[1:]):
            for i in range(21):
                q=[u+(v-u)*i/20 for u,v in zip(a,b)]
                self.assertGreater(math.dist(q[:2],(3072,3072)),330)

    def test_authored_detour_is_preferred_over_shorter_unpainted_ground(self):
        points=[(1024,1024,128),(1536,1536,128),(2560,1536,128),(3328,1024,128)]
        graph=self.r.paths[0,0]={p:set() for p in points}
        for a,b in zip(points,points[1:]):
            graph[a].add(b)
            graph[b].add(a)
        path=self.r.route(points[0],points[-1])
        self.assertIn(points[1],path)
        self.assertIn(points[2],path)

