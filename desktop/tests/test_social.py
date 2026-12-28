import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import ConversationEngine


class Acquaintances(unittest.TestCase):
    speaker = {"id": "a@0.1", "name": "Anis"}
    target = {"id": "b@0.2", "name": "Balen", "guild": True}

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"memory.sqlite3"
        self.open()
        self.ctx=dict(available=[],gold=100,npc_gold=10,contacts=[self.target])
        self.seq=0

    def open(self):
        self.engine=ConversationEngine(self.path,"http://127.0.0.1","test")
        self.engine._generate=lambda *_: ("Welcome.", "", "", "unchanged")

    def say(self,line,who=None,turn=None):
        self.seq+=1
        return self.engine.reply("family",who or self.speaker,line,turn or str(self.seq),self.ctx)

    def welcome(self,who=None,family="family"):
        return self.engine.open_relationship(family,who or self.target,True).get("greeting","")

    def test_explicit_two_turn_permission_one_person_and_alias_only(self):
        self.say("My name is Sara.")
        self.say("I owe you a favor, a meal")
        self.assertIn("Balen (guild)",self.say("Who can you introduce me to?"))
        self.assertIn("Balen as Ren?",self.say("Introduce me to your guild contact as Ren"))
        self.assertFalse(self.welcome())
        self.assertEqual(self.say("Yes, introduce me.",turn="t"),"Balen, meet Ren.")
        self.open()
        self.assertEqual(self.say("Yes, introduce me.",turn="t"),"Balen, meet Ren.")
        self.assertEqual(self.welcome(),"Well met, Ren. Anis introduced us.")
        self.assertFalse(self.welcome(family="different"))
        self.assertFalse(self.welcome(dict(self.target,id="b@0.3")))
        self.assertIn("Anis",self.say("Do you remember me?",self.target))
        self.assertIn("Ren",self.say("Who introduced me?",self.target))
        self.assertEqual(self.say("What favor do I owe you?",self.target),"You owe me nothing.")
        self.assertIn("meal",self.say("What favor do I owe you?"))
        self.say("Settle our favor")
        self.assertEqual(self.say("What favor do I owe you?"),"You owe me nothing.")
        self.say("Call me Ana.",self.target)
        self.assertIn("Ana",self.welcome())
        self.assertNotIn("Sara",self.welcome())
        self.assertIn("Ren",self.say("Who introduced us?",self.target))

    def test_missing_ambiguous_or_changed_contact(self):
        other=dict(self.target,id="b@0.3")
        self.ctx["contacts"].append(other)
        self.assertIn("which person",self.say("Introduce me to Balen as Ren"))
        self.ctx["contacts"]=[self.target]
        self.say("Introduce me to Balen as Ren")
        self.ctx["contacts"]=[other]
        self.assertIn("haven't shared",self.say("Yes introduce me"))
        self.assertFalse(self.welcome())
        self.assertFalse(self.welcome(other))

    def test_no_negated_or_stale_consent_or_actions_off(self):
        for line in ("Do not introduce me to Balen as Ren", "Yes, introduce me?", "What favor do I owe you?"):
            self.say("Introduce me to Balen as Ren")
            self.say(line)
            self.assertIn("again", self.say("Yes introduce me"))
            self.assertFalse(self.welcome())
        self.ctx=None
        self.assertIn("Enable",self.say("Introduce me to Balen as Ren"))

    def test_death_removes_links_and_replay_cannot_restore_them(self):
        self.say("Introduce me to Balen as Ren")
        self.say("Yes introduce me",turn="t")
        self.engine.death("family",self.target["id"],"death-t",int(time.time())-86500)
        self.say("Yes introduce me",turn="t")
        self.assertFalse(self.welcome())
        self.say("Introduce me to Balen as Ren")
        self.say("Yes introduce me")
        self.assertIn("Ren", self.welcome())
        self.engine.death("family",self.speaker["id"],"death-s",int(time.time())-86500)
        self.assertFalse(self.welcome())
