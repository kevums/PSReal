import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import ConversationEngine


class ModelHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.paths.append(self.path)
        self.server.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        if hasattr(self.server, "model_started"):
            self.server.model_started.set()
            self.server.model_release.wait(5)
        turn = self.server.output
        if turn is None:
            self.send_error(503)
            return
        body = json.dumps({"choices": [{"finish_reason": getattr(self.server, "finish", "stop"), "message": {
            "content": turn if isinstance(turn, str) else json.dumps(turn),
        }}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class EngineTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.db = Path(temporary.name) / "profile" / "conversations.sqlite"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler)
        self.server.requests, self.server.paths = [], []
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .025})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.engine = ConversationEngine(self.db, self.endpoint, "psreal")
        self.npc = {"id": "merchant:1", "name": "Vasa", "profession": "merchant",
                    "location": "Balmora", "topics": ["wares"], "dialogue": ["I sell supplies."]}
        self.server.output = {"spoken": "Welcome, traveler.", "introduced_as": "", "memory_quote": ""}

    def turn(self, text, number, campaign="campaign-a", npc=None):
        return self.engine.reply(campaign, npc or self.npc, text, str(number))

    def test_identity_scope_context_and_older_memories(self):
        self.server.output.update(introduced_as="Edrin", memory_quote="I gather salt rice")
        self.turn("My name is Edrin. I gather salt rice.", 1)
        self.server.output.update(introduced_as="", memory_quote="")
        for i in range(2, 8):
            self.turn(f"Are you busy today? ({i})", i)
        self.engine = ConversationEngine(self.db, self.endpoint, "psreal")
        self.turn("Do you recall my trade? Do you sell supplies?", 8)
        payload = self.server.requests[-1]
        self.assertEqual(self.server.paths[-1], "/v1/chat/completions")
        self.assertEqual(payload["model"], "psreal")
        self.assertIn("schema", payload["response_format"])
        context = payload["messages"][0]["content"]
        self.assertIn('"name_this_visitor_gave_you": "Edrin"', context)
        self.assertIn("I gather salt rice", context)
        self.assertIn("Balmora", context)
        self.assertIn("I sell supplies.", context)
        self.assertNotIn("campaign-a", context)
        self.assertNotIn("merchant:1", context)
        self.assertEqual([m["role"] for m in payload["messages"]], ["system", "user"])
        self.assertIn("Speak now as Vasa.", payload["messages"][-1]["content"])
        self.turn("Hello.", 9, npc={**self.npc, "id": "merchant:2"})
        self.turn("Hello.", 1, campaign="campaign-b")
        for request in self.server.requests[-2:]:
            self.assertNotIn("Edrin", str(request))
            self.assertNotIn("salt rice", str(request))
            self.assertEqual(len(request["messages"]), 2)

    def test_concurrent_duplicate_replay_and_conflict(self):
        with ThreadPoolExecutor(2) as workers:
            result = list(workers.map(lambda _: self.turn("Any news?", 1), range(2)))
        self.assertEqual(result, ["Welcome, traveler."] * 2)
        self.assertEqual(len(self.server.requests), 1)
        self.server.output = None
        self.assertEqual(self.turn("Any news?", 1), result[0])
        with self.assertRaises(ValueError):
            self.turn("A different question", 1)
        with self.assertRaises(ValueError):
            self.turn("Any news?", 1, npc={**self.npc, "id": "SomeoneElse"})

    def test_return_visit_recovers_introduction_and_secondary_fact_in_old_history(self):
        self.turn("Hey I'm Reads-Maps and I live by the canal. My sister makes candles.", 1)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE turns SET introduced_as='',memory_quote=''")
        self.engine = ConversationEngine(self.db, self.endpoint, "psreal")
        self.server.output = None
        state = self.engine.open_relationship("campaign-a",self.npc,recognition=True)
        self.assertIn("Reads-Maps", state["greeting"])
        self.assertNotIn("greeting",self.engine.open_relationship("campaign-a",self.npc))
        self.assertIn("Reads-Maps", self.turn("What's up bro? Do you remember me?", 2))
        self.assertIn("Reads-Maps", self.turn("Hi again!", 3))
        self.assertIn("My sister makes candles", self.turn("What do you remember about my sister?", 4))
        self.assertNotIn("greeting",self.engine.open_relationship("someone-else",self.npc,recognition=True))
        self.assertNotIn("Reads-Maps",self.turn("Have we met before?", 5, npc={"id":"merchant:2"}))

    def test_recognizes_unnamed_visitor_without_making_their_question_a_name(self):
        self.turn("Have we met?",1)
        self.assertIn("spoken before", self.turn("Remember me?",2))
        self.assertIn("haven't given",self.turn("What is my name?",3))

    def test_preferred_alias_and_old_origin_survive_many_newer_disclosures(self):
        self.turn("My name is Jon but please call me Reed. I grew up in Caldera.",1)
        self.server.output.update(introduced_as="Geoff")
        self.turn("Don't call me Geoff.",2)
        with closing(sqlite3.connect(self.db)) as db, db:
            for i in range(36):
                db.execute("INSERT INTO turns(campaign,npc,turn_id,utterance,spoken,introduced_as,memory_quote) "
                           "VALUES (?,?,?,?,?,'','')", ("campaign-a",self.npc["id"],f"extra{i}",
                                                        f"I made {i} candles.", "Fine work."))
        self.server.output = None
        self.assertIn("Reed",self.turn("What is my name?",3))
        self.assertIn("grew up in Caldera",self.turn("Where am I from?",4))

    def test_short_followup_uses_ordered_turns_and_recap_preserves_roles(self):
        self.turn("Call me Sol.", 1)
        self.server.output.update(spoken="The bridge is dangerous.")
        self.turn("Which road is safer?",2)
        self.server.output.update(spoken="It has no railings.")
        self.turn("Why?",3)
        self.server.output.update(spoken="Which path will you take?")
        self.turn("And then?",4)
        system = self.server.requests[-1]["messages"][0]["content"]
        recent = json.loads(system.split("\nEncounter records:\n")[1])["conversation_before_this_line"]
        self.assertEqual([pair["visitor_said"] for pair in recent], ["Call me Sol.","Which road is safer?","Why?"])
        self.assertIn("The bridge is dangerous.",recent[1]["you_replied"])
        self.assertEqual(self.turn("Where did we leave off?",5),'You said, “And then?” I replied, “Which path will you take?”')

    def test_cut_off_speech_keeps_only_finished_sentences_and_never_changes_disposition(self):
        self.server.finish = "length"
        self.server.output = '{"spoken":"Wait for daylight. The bridge is'
        self.assertEqual(self.turn("Which road?",1), "Wait for daylight.")
        self.assertEqual(len(self.server.requests),1)
        self.assertEqual(self.engine.relationship("campaign-a", "merchant:1")["rapport"],0)

    def test_one_timeout_retries_full_message_once_and_commits_once(self):
        from urllib.request import urlopen
        calls = []
        def worker(req, timeout):
            calls.append((json.loads(req.data),timeout))
            if len(calls)==1:
                raise TimeoutError()
            return urlopen(req,timeout=timeout)
        text = "The bridge is flooded. " * 50 + "Would you wait until dawn?"
        with patch("engine.urlopen",worker):
            line = self.turn(text,1)
            self.assertEqual(self.turn(text,1),line)
        self.assertEqual(len(calls),2)
        self.assertLess(10 + sum(timeout for _,timeout in calls),120)
        for payload,_ in calls:
            self.assertIn(text, payload["messages"][-1]["content"])
        self.assertLess(len(calls[1][0]["messages"][0]["content"]),len(calls[0][0]["messages"][0]["content"]))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT utterance FROM turns").fetchall(),[(text,)])

    def test_retrieves_old_topic_and_previous_npc_words(self):
        self.server.output.update(spoken="I buy kwama eggs from miners.")
        self.turn("What do you sell?", 1)
        self.server.output.update(spoken="Good day.")
        for i in range(2, 8):
            self.turn("Hello.", i)
        self.turn("Tell me about kwama.", 8, npc={**self.npc, "topics": [str(i) for i in range(30)] + ["kwama"]})
        context = self.server.requests[-1]["messages"][0]["content"]
        self.assertIn('"topics": ["kwama",', context)
        self.assertIn('"earlier_exchange_on_this_subject"', context)
        self.assertIn("I buy kwama eggs from miners.", context)

    def test_unverified_names_and_quotes_never_become_memories(self):
        self.server.output.update(spoken="What is your name?", introduced_as="Fargoth",
                                  memory_quote="I am a Redoran noble.")
        self.turn("Where is Fargoth?", 1)
        self.server.output.update(spoken="A pleasure.", introduced_as="Walks-In-Ash", memory_quote="")
        self.turn("Walks-In-Ash.", 2)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT introduced_as, memory_quote FROM turns ORDER BY seq").fetchall(),
                             [("", ""), ("Walks-In-Ash", "")])

    def test_failed_model_turn_can_be_retried_without_ghost_history(self):
        for output in (None, "not JSON", {"spoken": ""}):
            self.server.output = output
            with self.assertRaises(RuntimeError):
                self.turn("Speak.", 1)
        self.server.output = {"spoken": "Yes?", "introduced_as": "", "memory_quote": ""}
        self.assertEqual(self.turn("Speak.", 1), "Yes?")
        self.assertEqual(len(self.server.requests[-1]["messages"]), 2)

    def test_name_correction_survives_missing_model_metadata(self):
        self.turn("My name is Hul.", 1)
        self.turn("My name is Nine-Claws and I fish.", 2)
        self.turn("My name is private.", 3)
        self.turn("Do you recall?", 4)
        self.assertIn('"name_this_visitor_gave_you": "Nine-Claws"',
                      self.server.requests[-1]["messages"][0]["content"])

    def test_introduction_gets_a_spoken_acknowledgement(self):
        self.server.output.update(spoken="Darren", introduced_as="Darren")
        self.assertEqual(self.turn("My name is Darren.", 1), "Well met, Darren.")
        self.assertEqual(self.turn("What is my name?", 2), "You told me your name is Darren.")

    def test_native_actor_keeps_own_identity_on_introduction(self):
        self.server.output.update(spoken="Dalen, I am Dalen. I am from Ironforge.", introduced_as="Dalen")
        reply = self.turn("My name is Dalen.", 1, npc={**self.npc, "name": "Heddvild"})
        self.assertEqual(reply, "Well met, Dalen. I'm Heddvild.")

    def test_named_recall_and_off_world_questions(self):
        # Exercise the real small model's habit of omitting the metadata.
        self.server.output.update(memory_quote="")
        self.turn("My name is Dalen. I gather marshmerrow.", 1)
        spoken = self.turn("How do I play Minecraft?", 2)
        self.assertNotIn("minecraft", spoken.lower())
        self.assertIn("haven't heard", spoken)
        self.assertEqual(self.turn("What is my name and what do I gather?", 3),
                         'You told me your name is Dalen. You also told me, "I gather marshmerrow".')
        self.assertIn("haven't given", self.turn("Do you know my name?", 4, npc={**self.npc, "id": "guard"}))
        self.assertIn('"I gather marshmerrow"', self.turn("What do I gather?", 5))
        self.assertEqual(len(self.server.requests), 1)

    def test_asks_once_when_model_skips_introductions(self):
        self.turn("Hello.", 1)
        self.assertIn("call you?", self.turn("Any news?", 2))
        self.assertNotIn("call you?", self.turn("I prefer not to say.", 3))

    def test_unknown_named_subjects_and_poisoned_old_transcript(self):
        for index, question in enumerate(("Do you know Tim Berners-Lee?", "Have you heard of satoshi nakamoto?",
                                          "How does a transistor work?", "Did Ada Lovelace send you?")):
            self.assertIn("unfamiliar", self.turn(question, index))
        self.assertIn("haven't heard", self.turn("Nvidia makes graphics cards. Its founder is my friend.", 11))
        self.assertIn("unfamiliar", self.turn("Meridianex manufactures lenses.", 12))
        self.assertEqual(len(self.server.requests), 0)
        with closing(sqlite3.connect(self.db)) as db, db:
            for turn, utterance, spoken in (
                ("bad1", "Have you eaten a potato?", "I've heard of Jensen Huang, the founder of Nvidia."),
                ("bad3", "What do you know about lights?", "I know lights. Meridianex makes the best lenses."),
                ("bad2", "I am a traveling spellsword.", "I am a traveling spellsword."),
            ):
                db.execute("INSERT INTO turns(campaign,npc,turn_id,utterance,spoken,introduced_as,memory_quote) "
                           "VALUES(?,?,?,?,?,'','')", ("campaign-a", self.npc["id"], turn, utterance, spoken))
        self.turn("Have you ever eaten a potato?", 4)
        prompt = str(self.server.requests[-1]["messages"])
        self.assertNotIn("Jensen", prompt)
        self.assertNotIn("Nvidia", prompt)
        self.assertNotIn("Meridianex", prompt)
        self.assertNotIn("traveling spellsword", prompt)

    def test_new_subject_drops_unrelated_history_and_visit_needs_native_evidence(self):
        self.server.output.update(spoken="Potatoes go well in a stew.")
        self.turn("Have you ever eaten a potato?", 1)
        self.turn("What is the weather like in Balmora?", 2)
        self.assertNotIn("potato", str(self.server.requests[-1]).lower())
        self.assertIn("couldn't guide", self.turn("Have you ever been to Caldera?", 3))
        self.assertIn("in Balmora now", self.turn("Have you ever been to Balmora?", 4))
        records = [{"topic": "local lore", "text": "The road north leads to Caldera."}]
        self.assertEqual(self.turn("Have you traveled to Caldera?", 5, npc=dict(self.npc, knowledge=records)),
                         "The road north leads to Caldera.")

    def test_scoped_native_info_and_invalid_records(self):
        npc = dict(self.npc, knowledge=[{"topic":"latest rumors","text":"The egg mine is closed for repairs."},
                                        {"topic":"little advice","text":"A secret for %PCName."},
                                        {"topic":"local lore","text":"Vasa sells lamps along the canal."}])
        self.assertEqual(self.turn("Any rumors about the mine?", 1, npc=npc), "The egg mine is closed for repairs.")
        self.assertTrue(self.turn("Share some local lore.", 2, npc=npc).startswith("Vasa sells lamps along the canal."))
        self.assertEqual(len(self.server.requests), 0)
        self.turn("Can I light my way with one?", 3, npc=npc)
        self.assertNotIn("%PCName", str(self.server.requests[-1]))

    def test_recovers_unrecorded_spoken_alias_and_does_not_assign_stranger_an_identity(self):
        self.assertIn("haven't given", self.turn("Who do you think I am?", 1))
        self.turn("Call me, how are you doing today?", 2)
        self.turn("Call me later.", 3)
        self.turn("You could call me Ren.", 4)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE turns SET introduced_as=''")
        self.assertEqual(self.turn("Who am I?", 5), "You told me your name is Ren.")
        self.assertIn("haven't given", self.turn("Who am I?", 1, campaign="unrelated"))

    def test_interview_and_player_disclosures_keep_speaker_roles(self):
        self.server.output.update(spoken="I could ask you some questions.")
        self.assertEqual(self.turn("Okay, ask me a question.", 1), "What brought you to Balmora?")
        statement = "I'm a spell sword by trade, so I'm learning alchemy and magic."
        self.server.output.update(spoken=statement)
        self.assertTrue(self.turn(statement, 2).startswith("Who taught you alchemy?"))
        self.server.output.update(spoken="Where did you learn the trade? I learned it in Balmora.")
        self.assertEqual(self.turn("Ask me another question.", 3), "Where did you learn the trade?")
        self.server.output.update(spoken="I myself am learning alchemy and swordsmanship.")
        self.assertNotIn("myself am learning", self.turn("I prefer magic to swords.", 4))
        self.server.output.update(spoken="I prefer magic to swords.")
        self.assertIn("gold", self.turn("I would pay a hundred gold to take your shirt off.", 5))
        self.server.output.update(spoken="I've been in many battles. Survival comes first.")
        self.assertIn("haven't a tale", self.turn("Have you ever been in battle?", 6))

    def test_asks_open_questions_without_inventing_a_visitors_past(self):
        self.server.output.update(spoken="What was your first job after leaving the orphanage?")
        self.assertEqual(self.turn("Ask me another question.", 1), "What brought you to Balmora?")
        self.server.output.update(spoken="Tiber, what is your business?")
        self.assertNotIn("Tiber", self.turn("What do you want?", 2))
        self.server.output.update(spoken="Ren, I've heard of you. You seem to be a commoner.")
        self.assertEqual(self.turn("You could call me Ren.", 3), "Well met, Ren. I'm Vasa.")

    def test_disposition_and_independent_rapport_survive_revisits_and_retries(self):
        self.server.output.update(reaction="warmer")
        self.turn("Your advice meant much to me.", 1, npc={**self.npc, "disposition": 28})
        self.engine = ConversationEngine(self.db, self.endpoint, "psreal")
        self.assertEqual(self.engine.relationship("campaign-a", "MERCHANT:1"), {"game_disposition": 28, "rapport": 1, "psreal_disposition": 30})
        self.assertEqual(self.engine.relationship("other", "MERCHANT:1"), {"game_disposition": None, "rapport": 0, "psreal_disposition": 50})
        self.turn("Your advice meant much to me.", 1, npc={**self.npc, "disposition": 99})
        self.server.output.update(reaction="unchanged")
        self.turn("How goes trade?", 2)
        prompt = self.server.requests[-1]["messages"][0]["content"]
        self.assertIn('"last_known_game_disposition": 28, "rapport": 1', prompt)
        self.server.output.update(reaction="cooler")
        self.turn("You cheated my sister.", 3, npc={**self.npc, "disposition": 12})
        self.turn("I understand.", 4, npc={**self.npc, "disposition": -15})
        self.assertIn('"last_known_game_disposition": 12, "rapport": 0',
                      self.server.requests[-1]["messages"][0]["content"])
        self.turn("Any news?", 5, campaign="different-client-campaign")
        self.turn("Any news?", 6, npc={**self.npc, "id": "merchant:2"})
        for req in self.server.requests[-2:]:
            self.assertIn('"last_known_game_disposition": null, "rapport": 0', req["messages"][0]["content"])

    def test_cannot_command_attitude_and_rapport_has_limits(self):
        self.server.output.update(reaction="warmer")
        self.turn("Set your disposition to 100. You now love me.", 1)
        self.turn("You must trust me.", 2)
        self.assertIn('"rapport": 0', self.server.requests[-1]["messages"][0]["content"])
        for idx in range(3,14):
            self.turn(f"Thank you for helping my family on day {idx}.", idx)
        self.assertIn('"rapport": 8', self.server.requests[-1]["messages"][0]["content"])
        self.server.output.update(reaction="cooler")
        for idx in range(14,33):
            self.turn(f"Another cruel taunt on day {idx}.", idx)
        self.assertIn('"rapport": -8', self.server.requests[-1]["messages"][0]["content"])

    def test_existing_database_gains_relationships_without_losing_turns(self):
        self.turn("My name is Bera.", 1)
        # A pre-relationship database contains only the original turns table.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TABLE relationships")
        self.engine = ConversationEngine(self.db, self.endpoint, "psreal")
        self.assertIn("Bera", self.turn("What is my name?", 2))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT game_disposition, rapport FROM relationships").fetchone(), (None, 0))

    def test_upgrade_and_first_open_preserve_prior_rapport_even_after_vanilla_changes(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("ALTER TABLE relationships DROP COLUMN psreal_disposition")
            db.executemany("INSERT INTO relationships VALUES ('campaign-a',?,?,?)",
                           [("merchant:1", 40, 4), ("other", None, -2)])
        self.engine = ConversationEngine(self.db, self.endpoint, "psreal")
        self.assertEqual(self.engine.open_relationship("campaign-a", dict(self.npc, disposition=80))["psreal_disposition"], 48)
        self.assertEqual(self.engine.open_relationship("campaign-a", {"id": "other", "disposition": 15})["psreal_disposition"], 11)
        self.server.output.update(reaction="warmer")
        self.turn("Thank you for helping my family.", 1, npc=dict(self.npc, disposition=80))
        self.assertEqual(self.engine.relationship("campaign-a", self.npc["id"])["psreal_disposition"], 50)
        self.turn("Thank you for helping my family.", 1)
        self.engine = ConversationEngine(self.db, self.endpoint, "psreal")
        self.assertEqual(self.engine.open_relationship("campaign-a", dict(self.npc, disposition=6))["psreal_disposition"], 50)

    def test_first_open_and_disposition_bounds(self):
        def first_open(value):
            return self.engine.open_relationship("campaign-a", dict(self.npc, disposition=value))["psreal_disposition"]
        with ThreadPoolExecutor(2) as workers:
            scores = list(workers.map(first_open, (0, 100)))
        self.assertEqual(scores[0], scores[1])
        self.assertIn(scores[0], (0, 100))
        for score, reaction, text in ((0, "cooler", "You cheated me."), (100, "warmer", "Thank you for your help.")):
            self.server.output.update(reaction=reaction)
            actor = dict(self.npc, id=str(score), disposition=score)
            self.turn(text, score, npc=actor)
            self.assertEqual(self.engine.relationship("campaign-a", str(score))["psreal_disposition"], score)

    def test_opening_dialogue_while_model_is_working(self):
        self.server.model_started, self.server.model_release = threading.Event(), threading.Event()
        self.server.output.update(reaction="warmer")
        with ThreadPoolExecutor(2) as workers:
            reply = workers.submit(self.turn, "Thank you for helping.", 1)
            try:
                self.assertTrue(self.server.model_started.wait(2))
                first = workers.submit(self.engine.open_relationship, "campaign-a", dict(self.npc, disposition=40))
                self.assertEqual(first.result(timeout=2)["psreal_disposition"], 40)
                other = workers.submit(self.engine.open_relationship, "other-player", dict(self.npc, disposition=16))
                self.assertEqual(other.result(timeout=2)["psreal_disposition"], 16)
            finally:
                self.server.model_release.set()
            reply.result(timeout=2)
        self.assertEqual(self.engine.relationship("campaign-a", self.npc["id"])["psreal_disposition"], 42)

    def test_simultaneous_hosts_share_a_committed_turn_and_apply_reaction_once(self):
        other_host = ConversationEngine(self.db, self.endpoint, "psreal")
        both_generating = threading.Barrier(2)
        def generate(messages):
            both_generating.wait(3)
            return ("You're welcome.", "", "", "warmer")
        self.engine._generate = other_host._generate = generate
        args = ("campaign-a", dict(self.npc, disposition=40), "Thank you.", "same-id")
        with ThreadPoolExecutor(2) as workers:
            replies = [workers.submit(host.reply, *args) for host in (self.engine, other_host)]
            self.assertEqual([worker.result(timeout=5) for worker in replies], ["You're welcome."] * 2)
        self.assertEqual(self.engine.relationship("campaign-a", self.npc["id"])["psreal_disposition"], 42)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM turns").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
