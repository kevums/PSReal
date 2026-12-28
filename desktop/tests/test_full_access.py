import json
from pathlib import Path
import sqlite3
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from full_access import World
from world_catalog import Catalog
from engine import ConversationEngine
from bridge import Companion
from world_speech import WorldSpeech
import expeditions
import resident_inventory

A='raena@0.1'
B='salas@0.2'

def resident(a,guard=False):
    return dict(id=a,name=a.split('@')[0].title(),cell='Town',pos=[4,5,6],race='Breton',job='scout',faction='Guild',personality=65,guard=guard,near=True)

def frame(*people,minute=700,shelter=False):
    return dict(minute=minute,cell='Town',place='Town',weather=2,charisma=60,appearance='a robe',shelter=shelter,actors=list(people),marks={})

class FullAccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'players.db'
        self.engine=ConversationEngine(self.path,'http://127.0.0.1:1','test')
        cat=Catalog();cat.people={p['id']:p for p in (resident(A),resident(B))}
        cat.places={'town':dict(cell='Town',region='town',pos=(4,5,6),kind='shop',name='Town'),
                    'inn':dict(cell='Inn',region='town',pos=(40,50,60),kind='tavern',name='Inn')}
        self.w=World(self.path,cat)
        self.assertEqual(self.w.sync('save',{}),'OFF')
        self.w.configure(enabled=1,frequency=100,pace=15,social=100,model=0)
    def test_passby_edit_reentry_isolation_and_disable(self):
        a=resident(A)
        r=self.w.sync('save',frame(a),10000);self.assertIn('S ',r)
        self.assertNotIn('S ',self.w.sync('save',frame(a),10005))
        self.w.sync('other',frame(a),10007)
        row=self.w.details('save',A)['lines'][0]
        self.w.edit_line('save',A,row['n'],'I baked bread today.')
        r=self.w.sync('save',frame(a,minute=720),12000)
        self.assertIn('I baked bread today.'.encode().hex(),r)
        self.w.edit_line('save',A,row['n'],None)
        self.assertEqual(self.w.details('save',A)['lines'],[])
        self.assertTrue(self.w.details('other',A)['lines'])
        token=self.w.details('save',A)['person']['token']
        self.w.reset('save',A)
        self.assertNotEqual(self.w.details('save',A)['person']['token'],token)
        msg=frame(a);msg['marks']={A:token};self.assertIn('R '+A.encode().hex(),self.w.sync('save',msg,12500))
        self.w.configure(enabled=0)
        self.assertEqual(World(self.path).residents(),[])
        self.assertEqual(self.w.sync('other',msg),'OFF')
    def test_offscreen_clock_contacts_co_travel_and_duty(self):
        self.w.sync('save',frame(),10000)
        force=lambda options,weights=None: ['social']
        with patch('random.Random.choices',side_effect=force):
            self.w.sync('save',frame(minute=825),10100)
        a,b=(self.w.details('save',p) for p in (A,B))
        self.assertEqual(a['person']['location'],'Inn');self.assertEqual(b['person']['location'],'Inn')
        self.assertTrue(a['friends']);self.assertEqual(a['friends'],b['friends'])
        self.assertIn('“',a['friends'][0]['last'])
        before=a['person']['due']
        self.w.sync('save',frame(minute=620),10200)
        self.assertEqual(before,self.w.details('save',A)['person']['due'])
        self.w.sync('save',frame(resident(A),minute=635,shelter=True),10220)
        self.assertEqual(self.w.details('save',A)['person']['location'],'Town')
        p=resident('guard@0.3',True)
        self.w.sync('save',frame(p,minute=900),10500)
        self.w.sync('save',frame(p,minute=1111),10600)
        self.assertEqual(self.w.details('save',p['id'])['person']['location'],'Town')
    def test_death_freezes_then_erases_only_affected_life(self):
        self.w.sync('save',frame(resident(A),resident(B)),10000)
        import lifecycle
        lifecycle.report(self.path,'save',A,'death-test',10000,now=10001)
        self.assertEqual(self.w.details('save',A)['person']['due'],2147483647)
        self.assertEqual(lifecycle.expire(self.path,now=10000+86400),[('save',A)])
        self.assertFalse(self.w.details('save',A)['person']);self.assertTrue(self.w.details('save',B)['person'])
    def test_restart_and_transaction_on_invalid_frame(self):
        self.w.sync('save',frame(resident(A)),10000)
        with self.assertRaises(ValueError): self.w.sync('save',frame(resident(A),{'id':'bad'},minute=890),10004)
        with self.w.db() as db:self.assertEqual(db.execute('SELECT clock FROM fa_world').fetchone()[0],700)
        self.assertEqual(World(self.path).details('save',A),self.w.details('save',A))
    def test_offline_rate_and_server_downtime(self):
        start=10000
        self.w.sync('save',frame(resident(A),minute=700),start)
        def clock():
            with self.w.db() as db:
                return db.execute('SELECT clock FROM fa_world WHERE c=?',('save',)).fetchone()[0]
        for elapsed in range(5,1801,5):
            self.w.advance_offline(start+elapsed)
        self.assertLessEqual(abs(clock()-(700+30*4)),1)
        before=clock()
        restarted=start+86400
        self.w.start_clock(restarted)
        self.w.advance_offline(restarted)
        self.assertEqual(clock(),before)
        self.w.advance_offline(restarted+60)
        self.assertEqual(clock(),before+4)
        self.w.sync('save',frame(resident(A),minute=680),restarted+61)
        self.assertEqual(clock(),before+4)
    def test_reset_does_not_touch_conversation_or_other_actor(self):
        self.w.sync('save',frame(resident(A),resident(B)),10000)
        with self.w.db() as db:
            db.execute("INSERT INTO relationships(campaign,npc,game_disposition,rapport,psreal_disposition) VALUES(?,?,55,2,57)",('save',A))
        token=self.w.details('save',B)['person']['token']
        self.w.reset('save',A)
        self.assertEqual(self.w.details('save',B)['person']['token'],token)
        self.w.reset()
        self.assertTrue(self.w.settings()['enabled'])
        self.assertEqual(self.engine.relationship('save',A)['psreal_disposition'],57)
    def test_audio_ticket_scope_and_reset(self):
        app=Companion(self.engine,None,None,None,lambda *a:None);app.world=self.w
        media=WorldSpeech(app);d=frame(resident(A))
        with patch('world_speech.system_voice',return_value=b'wav') as synth:
            payload=media.observe(('p','P'),'save',d,self.w.sync('save',d,10000))
            key=next(l for l in payload.splitlines() if l.startswith('S ')).split()[-1]
            with self.assertRaises(ValueError):media.audio(('q','Q'),key)
            self.assertEqual(media.audio(('p','P'),key),b'wav')
            synth.assert_called_once()
            self.assertEqual(media.audio(('p','P'),key),b'wav')
        self.w.reset('save',A)
        with self.assertRaises(ValueError):media.audio(('p','P'),key)

    def test_spoken_intro_survives_companion_restart(self):
        client=('p','P')
        app=Companion(self.engine,None,None,None,lambda *a:None);app.world=self.w
        data=frame(resident(A))
        body=self.w.sync('save',data,10000)
        def play():
            fresh=WorldSpeech(app)
            response=fresh.observe(client,'save',data,body)
            return fresh.audio(client,next(line for line in response.splitlines() if line.startswith('S ')).split()[-1])
        with patch('world_speech.system_voice',return_value=b'wav') as synth:
            self.assertEqual(play(),b'wav')
            self.assertEqual(play(),b'wav')
            self.assertEqual(synth.call_count,1)
        with self.w.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM fa_audio').fetchone()[0],1)
            n=db.execute('SELECT n FROM fa_line WHERE c=? AND id=?',('save',A)).fetchone()[0]
        self.w.edit_line('save',A,n,'A new greeting.')
        with self.w.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM fa_audio').fetchone()[0],0)

    def test_only_reuses_model_intro_in_the_same_scene(self):
        data=frame(resident(A))
        self.w.sync('save',data,10000)
        context=dict(place='Balmora',appearance='',weather=2,shelter=False,cell='Balmora',charisma=45)
        options=dict(self.w.settings(),model=1)
        with self.w.db() as db:
            person=db.execute('SELECT * FROM fa_actor WHERE c=? AND id=?',('save',A)).fetchone()
            scene=self.w.scene(person,context)
            db.execute('INSERT OR REPLACE INTO fa_draft(c,id,token,scene,line) VALUES(?,?,?,?,?)',('save',A,person['token'],scene,'I was watching the fog roll in.'))
            line=self.w.speak(db,'save',person,context,11000,options)
            self.assertEqual(line,'I was watching the fog roll in.')
            self.assertEqual(self.w.speak(db,'save',person,context,18000,options),line)
            self.assertNotEqual(self.w.speak(db,'save',person,dict(context,weather=0),25000,options),line)

    def test_inventory_search_pages_and_source_replacement(self):
        self.w.catalog.items['mine_key']='Old Mine Key'
        self.w.catalog.people[A]['stock']=[('mine_key',1)]
        self.w.sync('save',frame(),10000)
        def matches(word,source='all'):
            return [r['id'] for r in self.w.residents(item=word,source=source)]
        self.assertEqual(matches('MINE KEY','starting'),[A])
        def page(offset,rev,done,items):
            with self.w.db() as db:
                resident_inventory.observe(db,'save',dict(id=A,offset=offset,revision=rev,done=done,items=items),10010)
        page(0,'1',True,[['brass_key','A Brass Key',2,False],['gold_001','Gold',102,False]])
        self.assertEqual(matches('mine key'),[])
        self.assertEqual(matches('brass_KEY','observed'),[A])
        dozen=[['scrap','Scrap',1,False]]*12
        page(0,'2',False,dozen)
        page(12,'3',True,[['wrong','Wrong item',1,False]])
        self.assertEqual(matches('brass key'),[A]);self.assertEqual(matches('wrong'),[])
        page(12,'2',True,[['gate_key','East Gate Key',1,False]])
        self.assertEqual(matches('east Gate','observed'),[A]);self.assertEqual(matches('brass key'),[])
        self.assertEqual(next(i['qty'] for i in self.w.details('save',A)['holdings'][2] if i['ref']=='scrap'),12)
        with self.w.db() as db:
            db.execute('UPDATE fa_actor SET goods=? WHERE id=?',(json.dumps({'100% garnet':2,'sold-out':0}),B))
        self.assertEqual(matches('%','simulated'),[B]);self.assertEqual(matches('sold-out'),[])
        page(0,'4',True,[])
        self.assertEqual(matches('key'),[])
        self.w.reset('save',A)
        self.assertEqual(matches('mine key','starting'),[A])

    def test_one_character_at_a_time_and_the_last_played_first(self):
        self.assertEqual(self.w.characters(),[])
        self.w.sync('save',frame(resident(A)),10000)
        self.w.sync('other',frame(resident(A)),20000)
        self.assertEqual([w['c'] for w in self.w.characters()],['other','save'])
        self.assertEqual(len(self.w.residents()),4)
        for c in ('save','other'):
            rows=self.w.residents(character=c)
            self.assertEqual([(r['c'],r['id']) for r in rows],[(c,A),(c,B)])
            self.assertEqual([r['id'] for r in self.w.residents('salas',character=c)],[B])
        self.assertEqual([r['id'] for r in self.w.residents(sort='save',descending=True,character='save')],[B,A])
        self.w.sync('save',frame(resident(A)),30000)
        self.assertEqual([w['c'] for w in self.w.characters()],['save','other'])

    def test_roster_sort_then_paginate_and_preserve_age_on_reconnect(self):
        self.w.sync('save',frame(),10000)
        with self.w.db() as db:
            for i in range(180):
                actor=resident(f'person@0.{100+i}')
                self.w.new(db,'save',actor,700+i)
                db.execute('UPDATE fa_actor SET purse=?,personality=? WHERE c=? AND id=?',(i*10,200-i,'save',actor['id']))
            db.execute('UPDATE fa_world SET clock=1000')
        self.assertEqual(self.w.residents('person',1,sort='gold',descending=True)[0]['purse'],1790)
        self.assertEqual(self.w.residents('person',1,sort='gold',offset=101)[0]['purse'],1010)
        self.assertEqual(self.w.residents('person',1,sort='charisma',descending=True)[0]['personality'],200)
        self.assertEqual(self.w.residents('person',1,sort='age',descending=True)[0]['age'],300)
        self.w.sync('save',frame(minute=670),10100)
        self.assertEqual(self.w.residents('person',1,sort='age',descending=True)[0]['age'],300)
        self.assertEqual(self.w.residents('person',1,sort='uptime',descending=True)[0]['uptime'],75)
        self.w.start_clock(20000)
        self.w.advance_offline(20020)
        self.assertEqual(self.w.residents('person',1,sort='uptime',descending=True)[0]['uptime'],95)

    def test_party_contract_survives_restart_and_pays_only_near_search(self):
        self.w.sync('save',frame(),10000)
        cat=self.w.catalog
        cat.doors={'town':('#0,0',(20,30,4),'Town',(4,5,6)),
                   'qa egg mine':('#1,0',(8220,30,4),'QA Egg Mine',(20,30,4))}
        self.w.roads=expeditions.terrain(cat);self.w.sites=[cat.doors['qa egg mine']]
        with self.w.db() as db:
            a,b=[db.execute('SELECT * FROM fa_actor WHERE id=?',(i,)).fetchone() for i in (A,B)]
            self.assertTrue(expeditions.begin(self.w,db,'save',a,b,700,random.Random(8)))
            trip=expeditions.active(db,'save',A);due=trip['due'];wage=trip['wage']
        def talk(actor,words,tid):
            return self.engine.reply('save',dict(id=actor,name=actor,disposition=60),words,tid)
        join=talk(B,'Can I join you?','join')
        self.assertIn('QA Egg Mine',join);self.assertIn(str(wage),join)
        self.assertEqual(join,talk(B,'Can I join you?','join'))
        self.assertIn('already',talk(A,'Can I come along?','again'))
        self.assertIn('Town',talk(A,'How did you two meet?','met'))
        with World(self.path).db() as db:
            while True:
                trip=expeditions.active(db,'save',A)
                if trip['leg']==len(json.loads(trip['route']))-1:break
                expeditions.advance(db,'save',trip,trip['due'],random.Random(8),False)
            self.assertTrue(db.execute('SELECT 1 FROM fa_camp WHERE c=? AND actor=?',('save',A)).fetchone())
            self.assertFalse(expeditions.witness(db,'save','Town',{A:True}))
            self.assertFalse(expeditions.witness(db,'save','QA Egg Mine',{}))
            awarded=expeditions.witness(db,'save','QA Egg Mine',{B:True})
            self.assertEqual(int(awarded.split()[2]),wage)
            self.assertEqual(expeditions.witness(db,'save','QA Egg Mine',{A:True}),awarded)
            expeditions.advance(db,'save',trip,trip['due'],random.Random(8),False)
            self.assertFalse(expeditions.active(db,'save',B))
            self.assertEqual(db.execute('SELECT count(*) FROM fa_actor WHERE goods!=?',('{}',)).fetchone()[0],2)

    def test_exchange_waits_for_first_line_and_a_free_listener(self):
        a,b=resident(A),resident(B)
        self.w.sync('save',frame(),10000)
        with self.w.db() as db:
            db.execute("UPDATE fa_actor SET activity='social',due=999999")
        observation=dict(frame(a,b),overhear=True)
        def dialogue(now):
            return [row.split() for row in self.w.sync('save',observation,now).splitlines() if row.startswith('C ')]
        opening,=dialogue(10010)
        self.assertEqual(opening[1:3],[A.encode().hex(),B.encode().hex()])
        self.assertEqual(dialogue(10017),[])
        observation.update(heard=opening[3],speech_busy=True)
        self.assertEqual(dialogue(10018),[])
        observation['speech_busy']=False
        reply,=dialogue(10019)
        self.assertEqual(reply[1:4],[opening[2],opening[1],opening[3]])
        self.assertNotEqual(opening[-1],reply[-1])
        self.assertEqual(dialogue(10055),[])
        again,=dialogue(10600)
        observation['heard']=again[3]
        b['pos']=[600,5,6]
        self.assertEqual(dialogue(10607),[])
        b['pos']=a['pos']
        self.assertEqual(dialogue(10608),[])

    def test_local_model_can_answer_an_overheard_opening_without_blocking_delivery(self):
        self.w.configure(model=1,voice=0)
        self.w.sync('save',frame(),10000)
        with self.w.db() as db:db.execute("UPDATE fa_actor SET activity='social',due=999999")
        app=Companion(self.engine,None,None,None,lambda *args:None);app.world=self.w
        media=WorldSpeech(app)
        state=dict(frame(resident(A),resident(B)),overhear=True)
        with patch.object(media,'_model_line',return_value='I have a little time before supper.') as generate:
            payload=media.observe(('p','P'),'save',state,self.w.sync('save',state,10001))
            self.assertTrue(media.drafting.acquire(timeout=3));media.drafting.release()
        self.assertTrue(generate.called)
        opening=next(r for r in payload.splitlines() if r.startswith('C ')).split()
        state['heard']=opening[3]
        answer=self.w.sync('save',state,10009)
        self.assertIn('I have a little time before supper.'.encode().hex(),answer)

    def test_arrived_party_talks_about_searching_the_actual_site(self):
        state=dict(frame(resident(A),resident(B)),cell='Test Mine',place='Test Mine',overhear=True)
        self.w.sync('save',frame(),10000)
        with self.w.db() as db:
            legs=[['Town',[0,0,0]],['Test Mine',[4,5,6]]]
            db.execute('INSERT INTO fa_trip VALUES(?,?,?,?,?,?,1,?,0,?,0)',
                       ('save',A,B,'Test Mine','From Town',json.dumps(legs),100000,10))
            db.execute("UPDATE fa_actor SET activity='search',due=999999")
        row=next(line for line in self.w.sync('save',state,10020).splitlines() if line.startswith('C '))
        self.assertIn(bytes.fromhex(row.split()[4]).decode(),['Where shall we look first?','Found anything worth keeping?','Shall we stay together?'])

    def test_exchange_requires_a_supported_client_output_and_enabled_setting(self):
        for key,raw,opts in [('legacy',{},{}),('silent',{'overhear':True,'voice':False},{'popup':0}),
                             ('disabled',{'overhear':True},{'overhear':0})]:
            with self.subTest(key=key):
                self.w.configure(popup=1,overhear=1)
                self.w.configure(**opts)
                self.w.sync(key,frame(),10000)
                with self.w.db() as db:
                    db.execute("UPDATE fa_actor SET activity='social',due=999999 WHERE c=?",(key,))
                response=self.w.sync(key,dict(frame(resident(A),resident(B)),**raw),10025)
                self.assertFalse(any(line.startswith('C ') for line in response.splitlines()))

    def test_expedition_waits_for_observed_companion_and_resumes_offscreen(self):
        self.w.sync('save',frame(),10000)
        legs=[['#0,0',[200,100,0]],['#1,0',[8500,0,0]],['Test Mine',[1,2,3]]]
        with self.w.db() as db:
            db.execute('INSERT INTO fa_trip VALUES(?,?,?,?,?,?,0,?,0,?,0)',
                       ('save',A,B,'Test Mine','From Town',json.dumps(legs),700,10))
            def step(minute,now):
                trip=expeditions.active(db,'save',A)
                expeditions.advance(db,'save',trip,minute,random.Random(8),False,observed_at=now)
                return expeditions.active(db,'save',A)['leg']
            for actor,pos in [(A,[200,100,0]),(B,[1000,100,0])]:
                db.execute('INSERT INTO fa_observation VALUES(?,?,?,?,?)',('save',actor,'#0,0',json.dumps(pos),10000))
            self.assertEqual(step(700,10001),0)
            db.execute('UPDATE fa_observation SET pos=? WHERE id=?',('[248,100,0]',B))
            self.assertEqual(step(701,10002),1)
            self.assertEqual(step(731,10100),2)

    def test_meals_and_signed_feelings(self):
        self.w.sync('save',frame(),10000)
        with self.w.db() as db:
            db.execute('UPDATE fa_actor SET goods=?,needs=? WHERE id=?',('{"rations":2}','[80,5,5]',A))
            p=db.execute('SELECT * FROM fa_actor WHERE id=?',(A,)).fetchone()
            with patch('random.Random.choices',return_value=['eat']):
                self.w.step(db,'save',p,800,{'shelter':False},self.w.settings(db))
            a=db.execute('SELECT goods,needs FROM fa_actor WHERE id=?',(A,)).fetchone()
            self.assertEqual(json.loads(a[0])['rations'],1)
            self.assertLess(json.loads(a[1])[0],40)
            db.execute('INSERT OR REPLACE INTO fa_social VALUES(?,?,?,?,?,?)',('save',A,B,20,8,'shared a meal'))
        npc=dict(id=A,name='Raena',disposition=60)
        self.assertIn('love Salas',self.engine.reply('save',npc,'Who do you love?','fond'))
        with self.w.db() as db:db.execute('UPDATE fa_social SET affinity=-20')
        self.assertIn('hate Salas',self.engine.reply('save',npc,'Who do you hate?','enemy'))

    def test_party_reappears_on_a_real_waypoint_after_reloading_beside_target(self):
        self.w.catalog.path_nodes['mine']=[(10,0,0),(900,0,0),(3300,0,0)]
        saved=(0,0,0)
        with self.w.db() as db:
            def position(seen):
                return expeditions.arrival_point(db,'save',A,'Mine',saved,seen,self.w.catalog)
            self.assertEqual(position([]),saved)
            self.assertEqual(position([A]),saved)
            self.assertEqual(position([]),saved)
            self.assertEqual(position([]),(900,0,0))
            self.assertEqual(position([A]),saved)
