"""Exercise a real worker exit while an external PSReal client remains paired."""
import http.client
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import runtime


class WorkerRecoveryTest(unittest.TestCase):
    def test_worker_restarts_without_repairing_or_restarting_the_listener(self):
        # The child provides the same loopback health route as llama-server.
        fixture = """
from http.server import BaseHTTPRequestHandler, HTTPServer
import sys
class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
    def log_message(self, *args):
        pass
HTTPServer(('127.0.0.1', int(sys.argv[1])), Health).serve_forever()
"""
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            model = root / "health.py"
            model.write_text(fixture, encoding="utf-8")
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            config = runtime.defaults(root)
            config.update(model=str(model), llama_cli=sys.executable, port=port)
            stop = threading.Event()
            events, errors, children = queue.Queue(), [], []
            original_popen = subprocess.Popen

            def spawn(args, **kwargs):
                child = original_popen([sys.executable, str(model), args[args.index("--port") + 1]], **kwargs)
                children.append(child)
                return child

            def serve():
                try:
                    runtime.run_service(root, config, stop, lambda kind, value: events.put(kind))
                except Exception as error:
                    errors.append(error)

            def status(key):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    conn.request("GET", "/v1/status", headers={"X-PSReal-Key": key})
                    reply = conn.getresponse()
                    reply.read()
                    return reply.status, reply.getheader("Retry-After")
                finally:
                    conn.close()

            with patch.object(runtime.subprocess, "Popen", spawn):
                worker = threading.Thread(target=serve)
                worker.start()
                try:
                    self.assertEqual(events.get(timeout=10), "ready")
                    self.assertEqual(status(config["key"]), (200, None))
                    self.assertEqual(events.get(timeout=3), "connection")
                    children[0].kill()
                    self.assertEqual(events.get(timeout=5), "restarting")
                    self.assertEqual(status(config["key"]), (503, "2"))
                    self.assertEqual(status("0"), (403, None))
                    while events.get(timeout=10) != "ready":
                        pass
                    self.assertEqual(status(config["key"]), (200, None))
                finally:
                    stop.set()
                    worker.join(10)
            self.assertFalse(worker.is_alive())
            self.assertFalse(errors)
            self.assertEqual(len(children), 2)
            self.assertTrue(all(child.poll() is not None for child in children))
