import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge import BridgeServer, Companion
from runtime import PlayerFamilies


class RecordedEngines:
    def __init__(self):
        self.calls = []

    def reply(self, campaign, npc, text, turn_id):
        self.calls.append((campaign, npc["id"], text))
        return "Well met."

    def synthesize(self, npc, reply):
        return b"wave-reply"

    def relationship(self, campaign, npc_id):
        return {"game_disposition": 55, "rapport": 0, "psreal_disposition": 55}

    def transcribe(self, audio):
        if audio == b"wave-input":
            return "Hello."
        raise ValueError("Bad recording")


class WireTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "players.sqlite3"
        self.engines = RecordedEngines()
        self.families = PlayerFamilies(self.path)
        self.events = []
        ids = {"12345": ("p1", "Local"), "98765": ("remote:test", "Visitor")}
        app = Companion(self.engines, self.engines, self.families.resolve, ids.get, lambda *e: self.events.append(e))
        self.server = BridgeServer(("127.0.0.1", 0), app)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, route, data=None, **headers):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=1)
        defaults = {"X-PSReal-Key": "12345", "Accept": "text/plain"}
        try:
            conn.request("GET" if data is None else "POST", route, data, defaults | headers)
            res = conn.getresponse()
            self.response_headers = res.headers
            return res.status, res.read()
        finally:
            conn.close()

    def test_pairing_and_console_voice_turn(self):
        self.assertEqual(self.request("/v1/status", **{"X-PSReal-Key": "0000"})[0], 403)
        self.assertEqual(self.request("/v1/status"), (200, b"OK"))
        status, text = self.request("/v1/transcribe", b"wave-input", **{"Content-Type": "audio/wav"})
        self.assertEqual((status, text), (200, b"Hello."))
        turn = {"npc": {"id": "Eldafire@0.1"}, "turn_id": "ps3-10-1", "text": text.decode()}
        for i in range(2):
            self.assertEqual(self.request("/v1/turn", json.dumps(turn), **{"Content-Type": "application/json"}), (200, b"Well met."))
            self.assertEqual(self.response_headers["X-PSReal-Disposition"], "55")
        self.assertEqual(len(self.engines.calls), 1)
        # A replay after later conversation still reports the current bar.
        self.engines.relationship = lambda *_: {"game_disposition": 55, "rapport": 1, "psreal_disposition": 57}
        self.assertEqual(self.request("/v1/turn", json.dumps(turn), **{"Content-Type": "application/json"}), (200, b"Well met."))
        self.assertEqual(self.response_headers["X-PSReal-Disposition"], "57")
        self.assertEqual(self.request("/v1/audio/ps3-10-1"), (200, b"wave-reply"))
        self.assertEqual(self.request("/v1/audio/missing")[0], 404)
        self.assertEqual(self.request("/v1/turn", b"x", **{"Content-Type": "application/json"})[0], 400)
        self.assertEqual(self.request("/v1/transcribe", b"x", **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual([e[0] for e in self.events], ["connection", "turn"])

    def test_save_family_adopts_first_encounters_and_survives_restart(self):
        pre_save = self.families.resolve("p1", "")
        self.assertEqual(pre_save, self.families.resolve("p1", "save-1"))
        fresh = PlayerFamilies(self.path)
        self.assertNotEqual(fresh.resolve("p1", "save-2"), pre_save)
        self.assertEqual(fresh.resolve("p1", "save-1"), pre_save)
        self.assertNotEqual(fresh.resolve("other", "save-1"), pre_save)
        self.assertNotEqual(fresh.resolve("p1", ""), pre_save)

    def test_bodyguard_claim_and_return_greeting_over_the_console_protocol(self):
        from engine import ConversationEngine
        engine = ConversationEngine(self.path, "http://localhost:1", "test")
        engine._generate = lambda _: ("Good to meet you.", "", "", "unchanged")
        self.server.companion.engine = engine
        who = {"npc":{"id":"guard@1.41"}, "player_id":"save-2"}
        def post(path, fields):
            return self.request("/v1/"+path,json.dumps(dict(who,**fields)),**{"Content-Type":"application/json"})
        post("turn",dict(turn_id="intro",text="Call me Darin."))
        self.assertEqual(post("relationship",{}),(200,b"50"))
        self.assertIn(b"50\nGood to see you again, Darin",post("relationship",{"recognition":True})[1])
        ctx = {"available":["dismiss"],"gold":0,"npc_gold":0,"bodyguard":{"posts":["front hall"]}}
        turn = dict(turn_id="go",text="Go to the front hall.",action_context=ctx)
        for _ in range(2):
            self.assertEqual(post("turn",turn)[0],200)
            self.assertEqual(self.response_headers["X-PSReal-Action"],"guard 0 post:front hall")
        claim = dict(kind="guard",gold=0,turn_id="go",order="north")
        self.assertEqual(post("action/claim",claim)[0],404)
        claim["order"] = "post:front hall"
        self.assertEqual(post("action/claim",claim),(200,b"APPLY"))
        self.assertEqual(post("action/claim",claim),(200,b"USED"))
        ctx["bodyguard"]["posts"].clear()
        post("turn",turn)
        self.assertIsNone(self.response_headers.get("X-PSReal-Action"))

    def test_client_keys_isolate_duplicate_ids_and_audio(self):
        remote = {"X-PSReal-Key": "98765"}
        turn = {"npc": {"id": "same-npc"}, "player_id": "same-save", "turn_id": "same-turn", "text": "First player"}
        self.engines.reply = lambda campaign, npc, text, turn_id: text
        self.engines.synthesize = lambda npc, reply: reply.encode()
        def post(headers):
            return self.request("/v1/turn", json.dumps(turn), **{"Content-Type": "application/json", **headers})
        self.assertEqual(post({}), (200, b"First player"))
        self.assertEqual(self.request("/v1/audio/same-turn", **remote)[0], 404)
        turn["text"] = "Second player"
        self.assertEqual(post(remote), (200, b"Second player"))
        headers = {"Content-Type": "application/json", "Accept": "application/json", **remote}
        code, body = self.request("/v1/turn", json.dumps(turn), **headers)
        self.assertEqual((code, json.loads(body)["relationship"]), (200, {"game_disposition": 55, "rapport": 0, "psreal_disposition": 55}))
        self.assertEqual(self.response_headers["X-PSReal-Disposition"], "55")
        self.assertEqual(self.request("/v1/audio/same-turn"), (200, b"First player"))
        self.assertEqual(self.request("/v1/audio/same-turn", **remote), (200, b"Second player"))
        self.assertNotEqual(self.families.resolve("p1", "same-save"), self.families.resolve("remote:test", "same-save"))

    def test_opening_dialogue_fetches_only_this_clients_character_and_npc_score(self):
        from engine import ConversationEngine
        self.server.companion.engine = ConversationEngine(self.path, "http://127.0.0.1:1", "unused")
        def fetch(score, key="12345", family="same-save", actor="same-npc", accept="text/plain"):
            body = json.dumps({"player_id": family, "npc": {"id": actor, "disposition": score}})
            return self.request("/v1/relationship", body, **{
                "X-PSReal-Key": key, "Accept": accept, "Content-Type": "application/json"})

        self.assertEqual(fetch(40), (200, b"40"))
        self.assertEqual(fetch(80), (200, b"40"))
        self.assertEqual(fetch(25, key="98765"), (200, b"25"))
        self.assertEqual(fetch(8, family="other-save"), (200, b"8"))
        self.assertEqual(fetch(60, actor="other-npc"), (200, b"60"))
        self.assertEqual(fetch(99, key="0000")[0], 403)
        self.assertEqual(fetch(99, actor=" ")[0], 400)
        code, body = fetch(99, accept="application/json")
        self.assertEqual((code, json.loads(body)["psreal_disposition"]), (200, 40))

    def test_delayed_offline_events_and_turns_cannot_cross_client_profiles(self):
        self.request("/v1/status")
        primary = self.response_headers["X-PSReal-Client"]
        self.assertRegex(primary, r"^[0-9a-f]{64}$")
        guest = {"X-PSReal-Key": "98765", "Content-Type": "application/json"}
        self.request("/v1/status", **guest)
        self.assertNotEqual(primary, self.response_headers["X-PSReal-Client"])
        event = {"event": "death", "player_id": "copied-save", "npc": {"id": "same-actor"}, "client_tag": primary}
        self.assertEqual(self.request("/v1/lifecycle", json.dumps(event), **guest)[0], 409)
        self.assertEqual(self.request("/v1/turn", b"{}", **guest, **{"X-PSReal-For-Client": primary})[0], 409)
        self.assertFalse(self.engines.calls)


if __name__ == "__main__":
    unittest.main()
