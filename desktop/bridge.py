"""LAN bridge between an active Morrowind dialogue and the desktop engines."""

import json
import hashlib
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import actions
import voice_level
import openings


PORT = 4765
TURN_ID = re.compile(r"[A-Za-z0-9_.-]{1,96}\Z")


class HTTPError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def client_tag(client):
    return hashlib.sha256(("psreal-client\0" + client[0]).encode("utf-8")).hexdigest()


class Companion:
    def __init__(self, engine, voice, resolve_campaign, identify, publish):
        self.engine = engine
        self.voice = voice
        self.resolve_campaign = resolve_campaign
        self.identify = identify
        self.publish = publish
        self.replies = OrderedDict()
        self.lock = threading.Lock()
        self.turn_slot = threading.BoundedSemaphore(1)
        self.voice_slot = threading.BoundedSemaphore(1)
        self.expires_at = 0.0
        self.world = None
        self.ambient = None
        self.world_tick = 0.

    def invalidate(self, changed):
        if changed:
            changed = set(changed)
            with self.lock:
                for slot, item in list(self.replies.items()):
                    if (item["campaign"], item["npc"]["id"].strip().casefold()) in changed:
                        self.replies.pop(slot, None)

    def expire(self, campaign=None, npc=None):
        if hasattr(self.engine,"expire"):
            self.invalidate(self.engine.expire(campaign,npc.strip().casefold() if npc else None))

    def maintenance(self):
        now = time.monotonic()
        if self.world is not None and now>=self.world_tick:
            if self.world_tick and now-self.world_tick>75:
                self.world.start_clock()
            self.world_tick=now+5
            try:
                self.world.advance_offline()
                if self.ambient:self.ambient.prepare_idle()
            except sqlite3.OperationalError as exc:
                if (getattr(exc,"sqlite_errorcode",0)&255) not in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):raise
        if now >= self.expires_at:
            self.expires_at = now + 30
            try:
                self.expire()
            except sqlite3.OperationalError as exc:
                code = getattr(exc, "sqlite_errorcode", 0) & 255
                if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    raise
                self.expires_at = now + 2

    def death(self, client, payload):
        npc = payload.get("npc") if isinstance(payload,dict) else None
        if (not isinstance(npc,dict) or not isinstance(npc.get("id"),str)
                or not 0 < len(npc["id"].strip()) <= 256 or payload.get("event") != "death"):
            raise ValueError("Invalid NPC death report.")
        if "client_tag" in payload and payload["client_tag"] != client_tag(client):
            raise HTTPError(409, "This death report belongs to another player profile.")
        campaign = self.resolve_campaign(client[0],payload.get("player_id",""))
        self.invalidate(self.engine.death(campaign,npc["id"].strip().casefold(),payload.get("death_id"),payload.get("dead_at")))

    def relationship(self, client, payload):
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object.")
        npc = payload.get("npc")
        if not isinstance(npc, dict) or not isinstance(npc.get("id"), str) or not 0 < len(npc["id"].strip()) <= 256:
            raise ValueError("The game must select an NPC first.")
        campaign = self.resolve_campaign(client[0], payload.get("player_id", ""))
        self.expire(campaign,npc["id"])
        if payload.get("recognition") is True:
            return self.engine.open_relationship(campaign, npc, recognition=True)
        return self.engine.open_relationship(campaign, npc)

    def claim_action(self, client, payload):
        if not isinstance(payload, dict) or not isinstance(payload.get("npc"), dict):
            raise ValueError("Expected an actor and an action.")
        npc, turn_id = payload["npc"].get("id"), payload.get("turn_id")
        kind, gold = payload.get("kind"), payload.get("gold")
        if (not isinstance(npc,str) or not 0 < len(npc.strip()) <= 256
                or not isinstance(turn_id,str) or not TURN_ID.fullmatch(turn_id)
                or kind not in actions.KINDS or type(gold) is not int or not 0 <= gold <= 10000):
            raise ValueError("Invalid action claim.")
        campaign = self.resolve_campaign(client[0], payload.get("player_id",""))
        self.expire(campaign,npc)
        if kind == "gather":
            target, quantity = payload.get("resource_id"), payload.get("quantity")
            if (not isinstance(target,str) or not target.isprintable() or not 0 < len(target.encode("utf-8")) <= 150
                    or type(quantity) is not int or not 1 <= quantity <= 5):
                raise ValueError("Supply the exact resource and quantity for this job.")
            claimed = self.engine.claim_action(campaign,npc,turn_id,kind,gold,target,quantity)
        elif kind == "guard":
            order = payload.get("order")
            if gold != 0 or not isinstance(order,str) or not 1 <= len(order) <= 31:
                raise ValueError("Supply the approved guard order.")
            claimed = self.engine.claim_action(campaign,npc,turn_id,kind,0,order=order)
        else:
            claimed = self.engine.claim_action(campaign,npc,turn_id,kind,gold)
        if claimed is None:
            raise HTTPError(404, "No matching approved action.")
        return claimed

    def turn(self, client, payload):
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object.")
        turn_id, npc, text = (payload.get(k) for k in ("turn_id", "npc", "text"))
        if not isinstance(turn_id, str) or not TURN_ID.fullmatch(turn_id):
            raise ValueError("Invalid turn ID.")
        if not isinstance(npc, dict) or not isinstance(npc.get("id"), str) or not npc["id"].strip():
            raise ValueError("The game must select an NPC first.")
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 1200:
            raise ValueError("Supply between 1 and 1200 characters of speech.")
        if not self.turn_slot.acquire(timeout=10):
            raise HTTPError(429, "The model is busy. Retry with the same turn ID.")
        try:
            scope, label = client
            campaign = self.resolve_campaign(scope, payload.get("player_id", ""))
            self.expire(campaign,npc["id"])
            action_context = payload.get("action_context")
            enabled = actions.capabilities(action_context)
            slot = (scope, turn_id)
            with self.lock:
                previous = self.replies.get(slot)
                if previous and hasattr(self.engine,"valid_turn") and not self.engine.valid_turn(
                        previous["campaign"],previous["npc"]["id"],turn_id):
                    self.replies.pop(slot)
                    previous = None
                if previous:
                    if (previous["campaign"], previous["npc"]["id"], previous["text"]) != (campaign, npc["id"], text):
                        raise ValueError("This turn ID was already used.")
                    result = {**previous["result"], "relationship": self.engine.relationship(campaign, npc["id"])}
                    if "action" in result and not actions.advertised(result["action"],enabled):
                        result.pop("action", None)
                    return result
            if action_context is None:
                reply = self.engine.reply(campaign, npc, text, turn_id)
            else:
                reply = self.engine.reply(campaign, npc, text, turn_id, action_context=action_context)
            result = {"turn_id": turn_id, "reply": reply, "relationship": self.engine.relationship(campaign, npc["id"])}
            if action_context is not None:
                action = self.engine.action(campaign,npc["id"],turn_id)
                if action and actions.advertised(action,enabled):
                    result["action"] = action
            record = dict(campaign=campaign, npc=npc, text=text, result=result, audio=None)
            with self.lock:
                self.replies[slot] = record
                if len(self.replies) > 32:
                    self.replies.popitem(last=False)
            self.publish("turn", (label, npc, text, reply))
            return result
        finally:
            self.turn_slot.release()

    def audio(self, client, turn_id):
        with self.lock:
            record = self.replies.get((client[0], turn_id))
        if record is None:
            raise HTTPError(404, "No spoken reply is available for that turn.")
        self.expire(record["campaign"],record["npc"]["id"])
        if hasattr(self.engine,"valid_turn") and not self.engine.valid_turn(record["campaign"],record["npc"]["id"],turn_id):
            raise HTTPError(404, "This NPC conversation expired.")
        if not self.voice_slot.acquire(timeout=25):
            raise HTTPError(429, "The speech engine is busy. Retry the audio request.")
        try:
            if record["audio"] is None:
                settings=self.world.settings() if self.world else {}
                if turn_id.startswith("street-") and settings.get('voice')==1:
                    # Use the same voice as the passerby, including setups that
                    # only have Windows speech enabled for the town.
                    from world_speech import system_voice
                    clip=system_voice(record["result"]["reply"])
                else:
                    clip = self.voice.synthesize(record["npc"], record["result"]["reply"])
                from voice import speech_tempo
                record["audio"] = speech_tempo(clip,settings.get('speech_rate',100))
            return record["audio"]
        finally:
            self.voice_slot.release()

    def transcribe(self, audio):
        if not self.voice_slot.acquire(timeout=25):
            raise HTTPError(429, "The speech engine is busy. Retry the recording.")
        try:
            return self.voice.transcribe(audio)
        finally:
            self.voice_slot.release()


class BridgeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    model_ready = staticmethod(lambda: True)

    def __init__(self, addr, companion):
        self.companion = companion
        self.slots = threading.BoundedSemaphore(10)
        super().__init__(addr, Handler)

    def handle_timeout(self):
        self.companion.maintenance()

    def service_actions(self):
        self.companion.maintenance()

    def process_request(self, request, client_address):
        if self.slots.acquire(blocking=False):
            super().process_request(request, client_address)
        else:
            self.shutdown_request(request)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def respond(self, code, content_type, body, disposition=None, action=None):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if getattr(self, "authenticated_tag", None):
            self.send_header("X-PSReal-Client", self.authenticated_tag)
        if code == 429 or (code == 503 and not self.server.model_ready()):
            self.send_header("Retry-After", "2")
        if disposition is not None:
            self.send_header("X-PSReal-Disposition", str(disposition))
        if action is not None:
            value = f"{action['kind']} {action['gold']}"
            if action["kind"] == "gather":
                value += f" {action['quantity']} {action['resource_id'].encode('utf-8').hex()}"
            elif action["kind"] == "guard":
                value += " " + action["order"]
            self.send_header("X-PSReal-Action",value)
        self.end_headers()
        self.wfile.write(body)

    def result(self, status, data, plain, disposition=None, action=None):
        if self.headers.get("Accept") == "text/plain":
            self.respond(status, "text/plain; charset=utf-8", plain.encode(), disposition, action)
        else:
            self.respond(status, "application/json", json.dumps(data, ensure_ascii=False).encode(), disposition, action)

    def body(self, content_type, limit):
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise HTTPError(411, "A content length is required.") from None
        if not 0 < size <= limit:
            raise HTTPError(413, "Request body is too large or empty.")
        # The paired client may still be sending its POST. Closing a socket
        # with unread input can reset it on Windows and hide the 415 reply.
        data = self.rfile.read(size)
        if len(data) != size:
            raise HTTPError(400, "Incomplete request body.")
        if self.headers.get_content_type() != content_type:
            raise HTTPError(415, f"Expected {content_type}.")
        return data

    def handle_api(self):
        app = self.server.companion
        try:
            key = self.headers.get("X-PSReal-Key", "")
            client = app.identify(key) if re.fullmatch(r"[0-9]{1,32}", key) and not self.headers.get("Origin") else None
            if client is None:
                raise HTTPError(403, "Check the pairing code in PlayStation Real.")
            self.authenticated_tag = client_tag(client)
            expected = self.headers.get("X-PSReal-For-Client")
            if expected is not None and expected != self.authenticated_tag:
                raise HTTPError(409, "The paired player profile has changed.")
            if self.path=="/v1/status" and not self.server.model_ready() and not (
                    app.world is not None and app.world.settings()['enabled']):
                raise HTTPError(503, "The local model is restarting.")
            if self.command == "GET" and self.path == "/v1/status":
                app.publish("connection", f"{client[1]} at {self.client_address[0]}")
                self.result(200, {"game": "Morrowind HD", "protocol": 1, "ready": True}, "OK")
            elif self.command == "POST" and self.path == "/v1/heard":
                payload=json.loads(self.body("application/json",4096).decode("utf-8"))
                if not app.world or not isinstance(payload,dict) or not all(
                        isinstance(payload.get(k),str) for k in ("player_id","id","line")):
                    raise ValueError("Invalid passing remark.")
                campaign=app.resolve_campaign(client[0],payload["player_id"])
                with app.world.db() as db:
                    verified=openings.confirm(db,campaign,payload["id"].casefold(),payload["line"])
                self.result(200,{"heard":verified},"OK" if verified else "OLD")
            elif self.command == "POST" and self.path == "/v1/transcribe":
                text = app.transcribe(self.body("audio/wav", 1_500_000))
                self.result(200, {"text": text}, text)
            elif self.command == "POST" and self.path == "/v1/turn":
                payload = json.loads(self.body("application/json", 32_768).decode("utf-8"))
                if not self.server.model_ready():
                    from expeditions import intent
                    local=False
                    if (app.world and app.world.settings()['enabled'] and isinstance(payload,dict)
                            and isinstance(payload.get('text'),str) and isinstance(payload.get("npc"),dict)
                            and isinstance(payload['npc'].get('id'),str)):
                        campaign=app.resolve_campaign(client[0],payload.get("player_id",""))
                        with app.world.db() as db:
                            opener=openings.current(db,(campaign,payload["npc"]["id"].strip().casefold()))
                        local=intent(payload['text']) or openings.response(opener,payload['text'])
                    if not local:
                        raise HTTPError(503,"The local model is restarting.")
                result = app.turn(client, payload)
                self.result(200, result, result["reply"], result["relationship"]["psreal_disposition"], result.get("action"))
            elif self.command == "POST" and self.path == "/v1/action/claim":
                payload = json.loads(self.body("application/json", 4096).decode("utf-8"))
                state = "APPLY" if app.claim_action(client,payload) else "USED"
                self.result(200, {"status":state}, state)
            elif self.command == "POST" and self.path == "/v1/world":
                payload = json.loads(self.body("application/json", 32768).decode("utf-8"))
                if not isinstance(payload,dict) or app.world is None:
                    raise HTTPError(400,"Full Access is unavailable.")
                if payload.get("probe") is True:
                    result = "ON" if app.world.settings()["enabled"] else "OFF"
                    if result=="ON":app.world.prewarm(payload.get("files"))
                else:
                    campaign = app.resolve_campaign(client[0],payload.get("player_id",""))
                    result = app.world.sync(campaign,payload)
                    if app.ambient:
                        result = app.ambient.observe(client,campaign,payload,result)
                self.result(200,{"world":result},result)
            elif self.command == "POST" and self.path == "/v1/lifecycle":
                app.death(client,json.loads(self.body("application/json",4096).decode("utf-8")))
                self.result(200,{"status":"OK"},"OK")
            elif self.command == "POST" and self.path == "/v1/relationship":
                payload = json.loads(self.body("application/json", 4096).decode("utf-8"))
                state = app.relationship(client, payload)
                line = str(state["psreal_disposition"])
                if state.get("greeting"):
                    line += "\n" + state["greeting"]
                self.result(200, state, line)
            elif self.command == "GET" and self.path.startswith("/v1/audio/"):
                key=self.path[len("/v1/audio/"):]
                clip=app.ambient.audio(client,key) if key.startswith("world.") and app.ambient else app.audio(client,key)
                self.respond(200, "audio/wav", voice_level.deliver(clip, self.headers.get("X-PSReal-Level") == "1"))
            else:
                raise HTTPError(404, "Unknown companion route.")
        except ConnectionError:
            return
        except (HTTPError, ValueError, RuntimeError, OSError, RecursionError, sqlite3.OperationalError) as exc:
            status = exc.status if isinstance(exc, HTTPError) else (400 if isinstance(exc, (ValueError, RecursionError)) else 503)
            if status == 503:
                app.publish("warning", str(exc))
            try:self.result(status, {"error": str(exc)}, str(exc))
            except ConnectionError:pass  # A save reload can close an in-flight world request.

    do_GET = handle_api
    do_POST = handle_api

    def log_message(self, fmt, *args):
        pass
