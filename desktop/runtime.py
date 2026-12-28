"""Start and stop the private model worker and the paired game listener together."""

import json
import hmac
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from contextlib import closing
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from bridge import BridgeServer, Companion, PORT
from clients import ClientRegistry
from engine import ConversationEngine
from setup_models import LLAMA_TAG, MODEL, WHISPER_MODEL, WHISPER_TAG, find_binary
from voice import VoiceEngine


def defaults(root):
    model_directory = root / "models"
    location = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    data = next((parent / "Morrowind" / "Data Files" for parent in list(location.parents)[:4]
                 if (parent / "Morrowind/Data Files/Sound/Vo").is_dir()), None)
    pocket = find_binary(root / "pocket-tts", "pocket-tts")
    return {
        "key": f"{secrets.randbelow(100_000_000):08d}",
        "port": PORT,
        "profiles": {"Player 1": uuid.uuid4().hex}, "profile": "Player 1",
        "llama_cli": find_binary(root / f"llama-{LLAMA_TAG}", "llama-server"),
        "model": str(model_directory / MODEL) if (model_directory / MODEL).is_file() else "",
        "whisper_cli": find_binary(root / f"whisper-{WHISPER_TAG}", "whisper-cli"),
        "whisper_model": str(model_directory / WHISPER_MODEL) if (model_directory / WHISPER_MODEL).is_file() else "",
        "piper_cli": shutil.which("piper") or "", "voice_map": str(root / "voices.json") if (root / "voices.json").is_file() else "",
        "pocket_cli": pocket, "data_files": str(data) if data else "",
    }


def load_settings(root):
    config = defaults(root)
    path = root / "settings.json"
    if path.exists():
        stored = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(stored, dict) or not isinstance(stored.get("profiles"), dict) or stored.get("profile") not in stored["profiles"]:
            raise ValueError(f"Invalid player profiles in {path}")
        config.update(stored)
    return config


def save_settings(root, config):
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, delete=False) as out:
        json.dump(config, out, ensure_ascii=False, indent=2)
    Path(out.name).replace(root / "settings.json")


def lan_addresses():
    addresses = []
    try:
        # Route lookup only. UDP connect sends no traffic.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect(("192.0.2.1", 9))
            addresses.append(route.getsockname()[0])
    except OSError:
        pass
    try:
        addresses.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return [ip for ip in dict.fromkeys(addresses) if ip != "0.0.0.0" and not ip.startswith("127.")]


class PlayerFamilies:
    """Associate an unsaved character's first meetings with their first save family."""

    def __init__(self, db_path):
        self.db_path = db_path
        with closing(sqlite3.connect(db_path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS player_families "
                       "(profile TEXT, family TEXT, campaign TEXT, PRIMARY KEY(profile,family))")

    def resolve(self, scope, family):
        if not isinstance(family, str) or len(family) > 200:
            raise ValueError("Invalid player identity.")
        with closing(sqlite3.connect(self.db_path, timeout=25)) as db, db:
            lookup = "SELECT campaign FROM player_families WHERE profile=? AND family=?"
            existing = db.execute(lookup, (scope, family)).fetchone()
            if existing:
                return existing[0]
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(lookup, (scope, family)).fetchone()
            if existing:
                return existing[0]
            # Newer games allocate an identity before meeting anyone. Only the
            # older save-family flow can adopt a legacy anonymous character.
            if family and not family.startswith("new-"):
                pending = db.execute("UPDATE player_families SET family=? WHERE profile=? AND family='' RETURNING campaign",
                                     (family, scope)).fetchone()
                if pending:
                    return pending[0]
            campaign = uuid.uuid4().hex
            db.execute("INSERT INTO player_families VALUES (?,?,?)", (scope, family, campaign))
            return campaign


def client_authenticator(root, config):
    registry = ClientRegistry(root, config["key"])
    primary = (config["profiles"][config["profile"]], config["profile"])

    def identify(code):
        if hmac.compare_digest(code.encode(), config["key"].encode()):
            return primary
        client = registry.authenticate(code)
        return ("remote:" + client.id, client.name) if client else None

    return identify


def wait_for_model(process, url, stop, log_name):
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 180
    while not stop.is_set():
        if process.poll() is not None:
            raise RuntimeError(f"llama-server exited during startup. See {log_name}")
        try:
            with opener.open(url + "/health", timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError(f"The model did not load within three minutes. See {log_name}")
        stop.wait(0.25)


def stop_model(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def run_service(root, config, stop, publish):
    executable = Path(config["llama_cli"]).expanduser()
    model = Path(config["model"]).expanduser()
    have_model=executable.is_file() and model.is_file()
    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = port_probe.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    engine = ConversationEngine(root / "players.sqlite3", url + "/v1", "psreal")
    voice = VoiceEngine(**{key: config[key] for key in ("whisper_cli", "whisper_model", "piper_cli", "voice_map", "pocket_cli", "data_files")})
    families = PlayerFamilies(root / "players.sqlite3")
    def publish_turn(kind, value):
        if not stop.is_set():
            publish(kind, value)
    companion = Companion(engine, voice, families.resolve, client_authenticator(root, config), publish_turn)
    from world_catalog import Catalog
    from full_access import World
    companion.world = World(engine.db_path, Catalog(config.get("data_files"),()))
    companion.world.start_clock()
    if not have_model and not companion.world.settings()['enabled']:
        raise ValueError("Select a conversation model under Models & voice, or enable Full Access for a simulation-only host.")
    from world_speech import WorldSpeech
    companion.ambient = WorldSpeech(companion)
    port_number = config.get("port", PORT)
    if type(port_number) is not int or not 1 <= port_number <= 65535:
        raise ValueError("The companion TCP port in settings.json must be between 1 and 65535.")
    with BridgeServer(("", port_number), companion) as server, (root / "model-server.log").open("wb") as log:
        args = [str(executable), "--model", str(model), "--host", "127.0.0.1", "--port", str(port),
                "--alias", "psreal", "--ctx-size", "6144", "--parallel", "1"]
        # This single-slot worker rebuilds NPC context from SQLite. Archiving older prompts
        # can consume gigabytes on a PC that is also running the game or speech synthesis.
        worker_env = os.environ.copy()
        worker_env.setdefault("LLAMA_ARG_CACHE_RAM", "0")
        worker_env.setdefault("LLAMA_ARG_CTX_CHECKPOINTS", "0")
        ready = threading.Event()
        listener = None
        process = None
        retry_seconds = 1
        def model_ready():
            worker = process
            return ready.is_set() and worker is not None and worker.poll() is None

        server.model_ready = model_ready
        try:
            if companion.world.settings()['enabled']:
                listener = threading.Thread(target=server.serve_forever,args=(0.25,),daemon=True)
                listener.start()
                if not have_model:
                    publish("ready",lan_addresses())
                    publish("progress","Full Access simulation is running. A conversation model can be added under Models & voice.")
                    stop.wait()
                    return
            while not stop.is_set():
                try:
                    process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log,
                                               stderr=subprocess.STDOUT, env=worker_env,
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    wait_for_model(process, url, stop, log.name)
                    if stop.is_set():
                        break
                    ready.set()
                    if listener is None:
                        listener = threading.Thread(target=server.serve_forever, args=(0.25,), daemon=True)
                        listener.start()
                    publish("ready", lan_addresses())
                    started = time.monotonic()
                    while not stop.wait(0.25) and process.poll() is None:
                        pass
                    if stop.is_set():
                        break
                    if time.monotonic() - started >= 30:
                        retry_seconds = 1
                    raise RuntimeError("The local model worker stopped.")
                except (OSError, RuntimeError) as exc:
                    if listener is None:
                        raise
                    publish("restarting", f"{exc} Restarting it in {retry_seconds}s.")
                finally:
                    ready.clear()
                    stop_model(process)
                    process = None
                stop.wait(retry_seconds)
                retry_seconds = min(30, retry_seconds * 2)
        finally:
            stop.set()
            if listener is not None:
                server.shutdown()
                listener.join()
