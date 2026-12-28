import concurrent.futures
import http.client
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from actions import KINDS, capabilities, negotiate
from bridge import BridgeServer, Companion
from engine import ConversationEngine
import lifecycle
from runtime import PlayerFamilies


class ActionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"players.sqlite"
        self.npc = {"id":"worker@1.1","name":"Ren","profession":"Commoner","location":"Caldera","disposition":50}
        self.available = {"available":list(KINDS),"gold":200,"npc_gold":50}
        self.engine = ConversationEngine(self.path,"http://127.0.0.1:9","test")
        self.engine._generate = lambda _: ("Let's talk.", "", "", "unchanged")
        self.engine._decide_offer = lambda *_: ("accept","base","none")

    def offer(self, line, num, *, npc=None, available=None):
        actor = npc or self.npc
        spoken = self.engine.reply("campaign",actor,line,str(num),self.available if available is None else available)
        return spoken, self.engine.action("campaign",actor["id"],str(num))

    def test_only_hired_bodyguards_take_orders_and_only_declared_rooms_are_destinations(self):
        self.assertIsNone(self.offer("Go north.",1)[1])
        self.available["bodyguard"] = {"posts":["kitchen","front hall"],"status":"I'm waiting."}
        for i,(text,order) in enumerate([
                ("Could you carry my iron shield for me?", "share"),("Wait here", "wait"),
                ("Please head north-east and wait there.", "northeast"),("Follow me", "follow"),
                ("Mark this room as kitchen.", "mark:kitchen"), ("Go to the front hall.","post:front hall"),
                ("Forget post kitchen", "forget:kitchen")],2):
            self.assertEqual(self.offer(text,i)[1],dict(kind="guard",order=order,turn_id=str(i),gold=0))
        self.assertEqual(self.offer("guard status",10),("I'm waiting.",None))
        for i,text in enumerate(("Go north or west.","Go to the dungeon.", "Don't go north.", "He said go north.",
                                 "Mark this room as hall\nof fame", "Go to the kitchen and dismiss yourself."),11):
            self.assertIsNone(self.offer(text,i)[1],text)
        self.assertIsNone(self.offer("You're dismissed.",20)[1])
        self.assertEqual(self.offer("Yes.",21)[1]["kind"],"dismiss")

    def test_persona_prices_and_followup_confirmation(self):
        self.engine._decide_offer = lambda *_: ("counter","base","stake")
        line, action = self.offer("Will you take your shirt off for ten gold?",1)
        self.assertIsNone(action)
        self.assertIn("85 gold",line)
        self.engine._decide_offer = lambda *_: ("accept","base","none")
        line, action = self.offer("I can pay one hundred gold.",2)
        self.assertEqual(action,{"kind":"undress","gold":100,"turn_id":"2"})
        for num, npc in enumerate(({"profession":"Temple priest","background":"I took a vow of modesty."},{"disposition":5}),3):
            _, action = self.offer("Will you take off your shirt for 150 gold?",num,npc=self.npc|{"id":str(num)}|npc)
            self.assertIsNone(action)
        line, action = self.offer("Can I hire you?",5,npc=self.npc|{"profession":"Scout"})
        self.assertIsNone(action)
        self.assertIn("30 gold",line)
        _, action = self.offer("Deal.",6,npc=self.npc|{"profession":"Scout"})
        self.assertEqual(action["gold"],30)
        self.assertIsNone(self.offer("Deal.",7)[1])
        self.assertEqual(self.offer("Will you take your shirt off for ten gold?",8)[1]["gold"],10)

    def test_native_availability_balances_and_consent(self):
        refused = [
            ("I don't want to play dice.", self.available),
            ("My friend wants to hire you for 100 gold.", self.available),
            ("Suppose I hire you for 100 gold?", self.available),
            ("Can we play dice for -5 gold?", self.available),
            ("Can we play dice for 2.5 gold?", self.available),
            ("Can we play dice for 10 or 40 gold?", self.available),
            ("Can we play dice for a million gold?", self.available),
            ("Would you not take off your shirt for 100 gold?", self.available),
            ("Will you follow me for 100 gold if my sister pays?", self.available),
            ("Will you scout the road to Vivec?",self.available),
            ("Will you take off your clothes for 100 gold?",self.available|{"available":[]}),
            ("I'll pay 300 gold to hire you.",self.available),
            ("Let's play dice for 100 gold.",self.available),
        ]
        for i,(line,context) in enumerate(refused):
            with self.subTest(line=line):
                self.assertIsNone(self.offer(line, f"refusal-{i}", available=context)[1])
        self.assertIsNone(self.offer("Can I hire you and play dice?",12)[1])
        _, wager = self.offer("Let's play a round of dice for twenty-five gold.",13)
        self.assertEqual((wager["kind"],wager["gold"]),("dice",25))
        self.assertEqual(self.offer("You're dismissed.",14)[1]["gold"],0)
        self.assertEqual(self.offer("Scout ahead for me.",15,npc=self.npc|{"profession":"Scout"})[1]["kind"],"dispatch")
        self.assertIsNone(self.offer("Go on a solo mission.",18,npc=self.npc|{"profession":"Scout"})[1])
        self.assertIsNone(self.offer("Can I hire you to build a watch for 120 gold?",19)[1])
        self.assertIn("back from patrol",self.offer("How did your scouting mission go?",16,
                      available=self.available|{"mission_status":"I am back from patrol."})[0])
        with self.assertRaises(ValueError):
            capabilities({"available":["dice"],"gold":True,"npc_gold":30})

    def test_model_controls_same_feasible_offer_and_agreed_terms_are_honored(self):
        speech = "Hey, take your clothes off for 100 gold."
        _, accepted = self.offer(speech,1)
        self.assertEqual(accepted["kind"],"change_clothes")
        self.engine._decide_offer = lambda *_: ("refuse","base","privacy")
        reply, refused = self.offer(speech,2)
        self.assertIn("private",reply)
        self.assertIsNone(refused)
        self.engine._decide_offer = lambda *_: ("counter","higher","stake")
        reply, action = self.offer(speech,3)
        self.assertIsNone(action)
        self.assertIn("150 gold",reply)
        self.engine._decide_offer = lambda *_: self.fail("An agreed price was reconsidered")
        self.assertEqual(self.offer("Agreed.",4)[1],{"kind":"change_clothes","gold":150,"turn_id":"4"})
        self.engine._decide_offer = lambda *_: ("accept","base","none")
        reply, action = self.offer(speech,5,available=self.available|{"available":["undress"]})
        self.assertIn("one outer garment",reply)
        self.assertIsNone(action)
        self.assertEqual(self.offer("Yes.",6,available=self.available|{"available":["undress"]})[1]["kind"],"undress")

    def test_concurrent_claim_restart_actor_scope_and_legacy_replay(self):
        line, receipt = self.offer("Will you follow me for 100 gold?",1)
        self.assertIsNotNone(receipt)
        self.assertEqual(self.offer("Will you follow me for 100 gold?",1), (line,receipt))
        self.assertIsNone(self.engine.claim_action("other",self.npc["id"],"1","hire",100))
        self.assertIsNone(self.engine.claim_action("campaign","other","1","hire",100))
        self.assertIsNone(self.engine.claim_action("campaign",self.npc["id"],"1","hire",99))
        def claim(_):
            worker = ConversationEngine(self.path,"http://127.0.0.1:9","test")
            return worker.claim_action("campaign",self.npc["id"],"1","hire",100)
        with concurrent.futures.ThreadPoolExecutor(4) as jobs:
            self.assertEqual(sorted(jobs.map(claim, range(4))), [False,False,False,True])
        self.engine.reply("legacy",self.npc,"Can I hire you for 100 gold?","1")
        self.assertIsNone(self.engine.action("legacy",self.npc["id"],"1"))
        self.offer("Let's play dice.",2)
        self.offer("I have changed my mind.",3)
        self.assertIsNone(self.engine.claim_action("campaign",self.npc["id"],"2","dice",0))

    def test_garment_cannot_change_after_price_quote(self):
        item = self.available | {"outer_item":"Common Shirt","outer_id":"common_shirt_01"}
        self.offer("How much to take your shirt off?",1,available=item)
        line, action = self.offer("Deal.",2,available=item|{"outer_id":"common_shirt_02"})
        self.assertIn("different garment",line)
        self.assertIsNone(action)

    def gather_context(self, *resources):
        return self.available | {"resources":list(resources or (
            {"id":"ingred saltrice_é","name":"Saltrice","quantity":4},
            {"id":"ingred_diamond_01","name":"Diamond","quantity":1}))}

    def test_named_collection_requires_local_exact_type_and_quantity(self):
        current = self.gather_context()
        for i,(line,qty,resource,fee) in enumerate((
                ("Collect 3 saltrice for 25 gold.",3,"ingred saltrice_é",25),
                ("Gather two units of salt rice for thirty gold.",2,"ingred saltrice_é",30),
                ("Can you find me a diamond for 10 gold?",1,"ingred_diamond_01",10),
                ("Bring me one diamond for 15 gold.",1,"ingred_diamond_01",15),
                ("I'll pay 40 gold to fetch two saltrice.",2,"ingred saltrice_é",40))):
            with self.subTest(line=line):
                spoken,action = self.offer(line,f"g-{i}",available=current)
                self.assertEqual(action,{"kind":"gather","turn_id":f"g-{i}","gold":fee,
                                         "resource_id":resource,"quantity":qty})
                self.assertIn(f"{qty} unit",spoken)
        for i,line in enumerate(("Collect 5 saltrice for 20 gold.", "Collect zero saltrice for 20 gold.",
                                 "Gather -1 saltrice for 20 gold.", "Gather 1.5 saltrice for 20 gold.",
                                 "Collect all the saltrice for 30 gold.","Collect a diamond and one saltrice for 10 gold.",
                                 "Gather one saltrice for 30 gold and a diamond.","Collect two pearls for 10 gold.",
                                 "Can I gather two saltrice for 20 gold?", "Pay me to collect a diamond for 30 gold.")):
            with self.subTest(line=line):
                self.assertIsNone(self.offer(line,f"no-{i}",available=current)[1])
        spoken,action = self.offer("Gather saltrice for 12 gold.", "unspecified",available=current)
        self.assertIsNone(action)
        self.assertIn("1 unit of Saltrice",spoken)
        self.assertEqual(self.offer("Deal.","single",available=current)[1]["quantity"],1)
        first = current["resources"][0]
        duplicated = self.gather_context(first,first|{"id":"second saltrice"})
        self.assertIn("more than one", self.offer("Collect two saltrice for 30 gold.","ambiguous",available=duplicated)[0])
        spoken,action = self.offer("What ingredients can you gather nearby?","list",available=current)
        self.assertIn("4 units of Saltrice",spoken)
        self.assertIn("1 unit of Diamond",spoken)
        self.assertIsNone(action)
        no_jobs = current | {"available":[]}
        self.assertNotIn("Saltrice", self.offer("What can you collect?","empty",available=no_jobs)[0])
        self.assertIsNone(self.offer("Bring me one diamond for 100 gold.","unavailable",available=no_jobs)[1])
        report = "Still on the way to the Saltrice. Nothing has been collected yet."
        self.assertEqual(self.offer("Did you gather the saltrice?","report",available=current|{"mission_status":report}),(report,None))
        for bad in (first|{"quantity":0}, first|{"quantity":6},first|{"id":"x"*151},first|{"quantity":True}):
            with self.assertRaises(ValueError):
                capabilities(self.gather_context(bad))

    def test_collection_counteroffer_persists_and_checks_actual_stock(self):
        current = self.gather_context()
        saltrice = current["resources"][0]
        self.engine._decide_offer = lambda *_: ("refuse","base","time")
        speech = "Gather three saltrice for 30 gold."
        self.assertIsNone(self.offer(speech,1,available=current)[1])
        self.engine._decide_offer = lambda *_: ("counter","higher","stake")
        spoken,action = self.offer(speech,2,available=current)
        self.assertIsNone(action)
        self.assertIn("3 units of Saltrice",spoken)
        self.assertIn("45 gold",spoken)
        for i,change in enumerate((saltrice|{"id":"other saltrice"},saltrice|{"quantity":2})):
            self.offer(speech,f"quote-{i}",available=current)
            spoken,action = self.offer("Deal.",f"deal-{i}",available=self.gather_context(change))
            self.assertIsNone(action)
            self.assertIn("no longer",spoken)
        self.offer(speech,9,available=current)
        self.engine = ConversationEngine(self.path,"http://127.0.0.1:9","test")
        self.engine._decide_offer = lambda *_: self.fail("Agreed terms changed after restart")
        _,claim = self.offer("Deal.",10,available=current)
        self.assertEqual(claim,{"kind":"gather","gold":45,"quantity":3,"resource_id":saltrice["id"],"turn_id":"10"})
        self.assertTrue(self.engine.claim_action("campaign",self.npc["id"],"10","gather",45,saltrice["id"],3))
        self.engine = ConversationEngine(self.path,"http://127.0.0.1:9","test")
        self.assertFalse(self.engine.claim_action("campaign",self.npc["id"],"10","gather",45,saltrice["id"],3))
        self.engine.death("campaign",self.npc["id"],"expired",int(time.time())-86405)
        self.assertIsNone(self.engine.claim_action("campaign",self.npc["id"],"10","gather",45,saltrice["id"],3))

    def test_wounds_and_worn_armor_require_consent_funds_and_same_target(self):
        current = self.available | {"repair_id":"iron_cuirass@0.718","repair_name":"Iron Cuirass"}
        for i,(line,kind,fee) in enumerate((("Can you treat my wounds for 20 gold?","treat",20),
                                             ("Fix my armour for 50 gold.","repair",50),
                                             ("Be my bodyguard for 25 gold.","hire",25),
                                             ("Act as my body guard for 35 gold.","hire",35),
                                             ("Act as my bodyguard for 40 gold.","hire",40))):
            with self.subTest(line=line):
                action = self.offer(line,f"service-{i}",available=current)[1]
                self.assertEqual((action["kind"],action["gold"]),(kind,fee))
                if kind == "repair":
                    self.assertEqual(action["repair_id"],current["repair_id"])
        for i,line in enumerate(("Patch me up.", "Mend my armor.","What would you charge to repair my armor?",
                                 "Patch me up for free.","Fix my armour for zero gold.")):
            spoken,action = self.offer(line,f"ask-{i}",available=current)
            self.assertIsNone(action)
            self.assertIn("gold",spoken)
            self.assertGreater(self.offer("Deal.",f"approved-{i}",available=current)[1]["gold"],0)
        self.assertIn("Iron Cuirass",self.offer("How much to fix my armor?","original",available=current)[0])
        swapped = current | {"repair_id":"iron_cuirass@0.999"}
        self.assertIn("different piece",self.offer("Deal.","swapped",available=swapped)[0])
        for i,line in enumerate(("Can you heal him for 20 gold?", "Mend my sword for 20 gold.",
                                 "Can you heal me of vampirism for 30 gold?", "Can I fix my armor for 20 gold?",
                                 "Repair my armor and my sword for 20 gold.")):
            self.assertIsNone(self.offer(line,f"unsupported-{i}",available=current)[1])
        for i,line in enumerate(("Patch me up for 20 gold.","Repair my armor for 20 gold.")):
            self.assertIsNone(self.offer(line,f"disabled-{i}",available=current|{"available":[]})[1])
            self.assertIsNone(self.offer(line,f"poor-{i}",available=current|{"gold":10})[1])
            self.engine._decide_offer = lambda *_: ("refuse","base","duty")
            self.assertIsNone(self.offer(line,f"refuse-{i}",available=current)[1])
            self.engine._decide_offer = lambda *_: ("accept","base","none")
        self.assertIsNone(self.offer("Mend my armor for 50 gold.","no-target",available=self.available)[1])

    def test_unsaved_family_tokens_isolate_introductions_offers_and_death_expiry(self):
        player = ("local-client", "Local")
        first = "new-1785662010123456-75401001-1"
        second = "new-1785662010123457-75402002-2"
        existing_save = "save-14710600104201232111"
        first_legacy_save = "save-12688031722573130167"
        families = PlayerFamilies(self.path)
        app = Companion(self.engine, None, families.resolve, None, lambda *_: None)

        def say(family, turn_id, text, score):
            return app.turn(player, {"player_id": family, "npc": self.npc | {"disposition": score},
                                     "turn_id": turn_id, "text": text, "action_context": self.available})

        # This row exists on hosts previously used by a game that sent no
        # identity before its first save. Neither new character can adopt it.
        saved_campaign = families.resolve(player[0], existing_save)
        say(existing_save, "saved-intro", "My name is Fol.", 62)
        legacy = families.resolve(player[0], "")
        say("", "legacy-intro", "You could call me Ril.", 50)
        say(first, "first-intro", "You could call me Daro.", 43)
        say(second, "second-intro", "You could call me Nara.", 78)
        first_campaign = families.resolve(player[0], first)
        second_campaign = families.resolve(player[0], second)
        self.assertEqual(len({legacy, saved_campaign, first_campaign, second_campaign}), 4)
        self.assertEqual(families.resolve(player[0], ""), legacy)
        self.assertEqual(say(first, "first-recall", "What is my name?", 43)["reply"], "You told me your name is Daro.")
        self.assertEqual(say(second, "second-recall", "What is my name?", 78)["reply"], "You told me your name is Nara.")
        first_offer = say(first, "first-offer", "How much to hire you for 95 gold?", 43)
        second_offer = say(second, "second-offer", "How much to remove one outer garment for 80 gold?", 78)
        self.assertIn("95 gold", first_offer["reply"])
        self.assertIn("80 gold", second_offer["reply"])
        self.assertNotEqual(first_offer["relationship"]["psreal_disposition"], second_offer["relationship"]["psreal_disposition"])

        died_at = int(time.time()) - 10
        death = {"event": "death", "npc": self.npc, "player_id": first, "death_id": "before-first-save", "dead_at": died_at}
        app.death(player, death)
        self.assertEqual(lifecycle.expire(self.path, now=died_at + 86399), [])
        self.assertEqual(lifecycle.expire(self.path, now=died_at + 86400), [(first_campaign, self.npc["id"])])

        # Reopening the companion and loading this character's saved token
        # reaches the very same campaign where its pre-save offer was made.
        families = PlayerFamilies(self.path)
        self.engine = ConversationEngine(self.path, "http://127.0.0.1:9", "test")
        self.engine._generate = lambda _: ("Let's talk.", "", "", "unchanged")
        app = Companion(self.engine, None, families.resolve, None, lambda *_: None)
        self.assertEqual(families.resolve(player[0], first), first_campaign)
        self.assertEqual(families.resolve(player[0], second), second_campaign)
        self.assertEqual(self.engine.relationship(first_campaign, self.npc["id"])["game_disposition"], None)
        self.assertEqual(self.engine.relationship(second_campaign, self.npc["id"]), second_offer["relationship"])
        self.assertNotIn("action", say(first, "first-deal", "Deal.", 43))
        self.assertEqual(say(second, "second-deal", "Deal.", 78)["action"],
                         {"kind": "undress", "gold": 80, "turn_id": "second-deal"})
        self.assertIn("haven't given", say(first, "first-after", "What is my name?", 43)["reply"])
        self.assertEqual(say(second, "second-after", "What is my name?", 78)["reply"], "You told me your name is Nara.")
        self.assertEqual(families.resolve(player[0], existing_save), saved_campaign)
        self.assertEqual(say(existing_save, "saved-recall", "What is my name?", 62)["reply"], "You told me your name is Fol.")
        self.assertEqual(families.resolve(player[0], first_legacy_save), legacy)
        self.assertEqual(say(first_legacy_save, "legacy-recall", "What is my name?", 50)["reply"], "You told me your name is Ril.")

    def test_scout_report_uses_only_the_current_native_result(self):
        state = {"psreal_disposition":70, "rapport":0}
        finished = "Scout returned before reaching the patrol point. No hostile encounter was confirmed."
        active = "Returning to the departure point after patrol."
        for native in (finished,active):
            current = capabilities(self.available | {"mission_status":native})
            for text in ("Give me your scouting report.", "Scouting report?", "How's the patrol going?",
                         "How did it go?", "What did you fight on the patrol?"):
                with self.subTest(native=native,text=text):
                    answer = negotiate(text,self.npc,current,state,None)
                    self.assertEqual((answer.spoken,answer.kind),(native,""))
            self.assertIsNone(negotiate("How did it go with your brother?",self.npc,current,state,None))
            self.assertIsNone(negotiate("Tell me about the scout class.",self.npc,current,state,None))
            self.assertIsNone(negotiate("What is a patrol?",self.npc,current,state,None))
        empty = capabilities(self.available)
        self.assertIsNone(negotiate("How did it go?",self.npc,empty,state,None))
        self.assertIn("no scouting report",negotiate("Scouting report?",self.npc,empty,state,None).spoken)
        self.assertIn("no scouting report",negotiate("Give me your patrol report.",self.npc,None,state,None).spoken)

    def test_one_outer_garment_and_gear_are_single_item_actions(self):
        for i,text in enumerate(("Remove one outer garment for 100 gold.", "Take off one outer garment for 100 gold.",
                                 "Will you take one piece of outer gear off for 100 gold?",
                                 "Remove one piece of outer clothing for 100 gold.")):
            with self.subTest(text=text):
                self.assertEqual(self.offer(text,i)[1]["kind"],"undress")

    def test_generation_in_flight_when_a_late_death_report_arrives(self):
        def during_offer(*_):
            self.engine.death("campaign",self.npc["id"],"earlier-death",int(time.time())-86401)
            return "accept","base","none"
        self.engine._decide_offer = during_offer
        with self.assertRaisesRegex(ValueError,"expired"):
            self.offer("Let's play dice.",1)
        self.assertIsNone(self.engine.action("campaign",self.npc["id"],"1"))

    def test_busy_expiry_does_not_terminate_listener(self):
        app = Companion(self.engine,None,None,None,None)
        def busy():
            error = sqlite3.OperationalError("database is locked")
            error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise error
        app.expire = busy
        before = time.monotonic()
        app.maintenance()
        self.assertLessEqual(app.expires_at, before + 3)
        self.assertGreater(app.expires_at, before)

    def test_authenticated_wire_and_real_time_reset(self):
        families = PlayerFamilies(self.path)
        voice = SimpleNamespace(synthesize=lambda *_: b"audio")
        app = Companion(self.engine,voice,families.resolve,
                        {"123":("primary","Player"),"456":("other","Other")}.get,lambda *_:None)
        server = BridgeServer(("127.0.0.1",0),app)
        worker = threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.03})
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        identity = {"npc":self.npc,"player_id":"save-1"}
        turn = identity|{"turn_id":"turn1","text":"Will you take off your shirt for 100 gold?","action_context":self.available}
        def request(path, data, key="123", plain=False):
            conn = http.client.HTTPConnection(*server.server_address,timeout=3)
            try:
                conn.request("POST" if data is not None else "GET",path,json.dumps(data) if data is not None else None,
                             {"X-PSReal-Key":key,"Content-Type":"application/json",
                                                          "Accept":"text/plain" if plain else "application/json"})
                result = conn.getresponse()
                body = result.read()
                return result.status, result.getheader("X-PSReal-Action"), body.decode() if plain else json.loads(body)
            finally:
                conn.close()
        status, header, body = request("/v1/turn",turn)
        self.assertEqual((status,header,body["action"]["kind"]),(200,"undress 100","undress"))
        legacy = turn.copy()
        legacy.pop("action_context")
        self.assertNotIn("action",request("/v1/turn",legacy)[2])
        claim = identity|{"turn_id":"turn1","kind":"undress","gold":100}
        self.assertEqual(request("/v1/action/claim",claim,key="456")[0],404)
        self.assertEqual(request("/v1/action/claim",claim,plain=True)[2],"APPLY")
        self.assertEqual(request("/v1/action/claim",claim,plain=True)[2],"USED")
        self.assertEqual(request("/v1/audio/turn1",None,plain=True)[2],"audio")
        death = identity|{"event":"death","death_id":"death-1","dead_at":int(time.time())-86401}
        self.assertEqual(request("/v1/lifecycle",death,key="0")[0],403)
        for _ in range(2):
            self.assertEqual(request("/v1/lifecycle",death,plain=True)[2],"OK")
        self.assertEqual(request("/v1/action/claim",claim)[0],404)
        self.assertEqual(request("/v1/audio/turn1",None,plain=True)[0],404)
        self.assertEqual(request("/v1/turn",turn)[0],400)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("select count(*) from action_offers").fetchone(),(0,))
        self.assertEqual(request("/v1/turn",turn|{"turn_id":"new-meeting"})[0],200)

        gathered = self.gather_context()
        resource = gathered["resources"][0]["id"]
        gather_turn = turn | {"turn_id":"fetch","text":"Bring me two saltrice for 30 gold.","action_context":gathered}
        status,header,body = request("/v1/turn",gather_turn)
        self.assertEqual((status,header),(200,f"gather 30 2 {resource.encode('utf-8').hex()}"))
        grant = {"turn_id":"fetch","kind":"gather","gold":30,"resource_id":resource,"quantity":2}
        self.assertEqual(body["action"],grant)
        self.assertEqual(request("/v1/turn",gather_turn,plain=True),(200,header,body["reply"]))
        depleted = gathered|{"resources":[gathered["resources"][0]|{"quantity":1}]}
        self.assertNotIn("action",request("/v1/turn",gather_turn|{"action_context":depleted})[2])
        bound = identity | grant
        for override,status in (({"resource_id":"other"},404),({"quantity":1},404),({"quantity":True},400),({"quantity":0},400)):
            self.assertEqual(request("/v1/action/claim",bound|override)[0],status)
        self.assertEqual(request("/v1/action/claim",bound,key="456")[0],404)
        self.assertEqual(request("/v1/action/claim",bound,plain=True)[2],"APPLY")
        self.assertEqual(request("/v1/action/claim",bound,plain=True)[2],"USED")
        for kind,line,fee in (("treat","Treat my wounds for 20 gold.",20),("repair","Mend my armor for 50 gold.",50)):
            current = self.available | {"repair_id":"armor@7","repair_name":"Iron Cuirass"}
            paid = turn | {"turn_id":kind,"text":line,"action_context":current}
            self.assertEqual(request("/v1/turn",paid,plain=True)[:2],(200,f"{kind} {fee}"))
            if kind == "repair":
                self.assertNotIn("action",request("/v1/turn",paid|{"action_context":current|{"repair_id":"armor@8"}})[2])
            consent = identity|{"turn_id":kind,"kind":kind,"gold":fee}
            self.assertEqual(request("/v1/action/claim",consent,plain=True)[2],"APPLY")
