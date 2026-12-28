import gc
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clients import ClientRegistry


class RegistryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.registry = ClientRegistry(self.root, "12345678")

    def test_live_credential_refresh_and_stable_identity(self):
        service = ClientRegistry(self.root, "12345678")
        player = self.registry.create("Alice")
        key = self.registry.get_code(player.id)
        self.assertEqual(service.authenticate(key), player)
        new_key = self.registry.rotate(player.id)
        self.assertIsNone(service.authenticate(key))
        self.assertEqual(service.authenticate(new_key), player)
        self.registry.revoke(player.id)
        self.assertIsNone(service.authenticate(new_key))
        self.assertFalse(service.list_clients()[0].active)
        fresh = ClientRegistry(self.root, "12345678")
        self.assertIsNone(fresh.get_code(player.id))
        restored = fresh.rotate(player.id)
        self.assertEqual(service.authenticate(restored), player)
        self.assertEqual(fresh.list_clients(), [player])

    def test_primary_and_retired_codes_cannot_be_issued(self):
        registry = ClientRegistry(self.root, "0000000000000001")
        with patch("clients.secrets.randbelow", side_effect=[1, 2, 2, 3, 2, 3, 4]):
            alice = registry.create("Alice")
            old = registry.get_code(alice.id)
            bob = registry.create("Bob")
            registry.revoke(alice.id)
            restored = registry.rotate(alice.id)
        self.assertEqual(int(old), 2)
        self.assertEqual(int(registry.get_code(bob.id)), 3)
        self.assertEqual(int(restored), 4)
        for invalid in (old, registry.primary_key, "12345678", "0" * 15, "１" * 16, None):
            self.assertIsNone(registry.authenticate(invalid))

    def test_concurrent_creation_and_duplicate_labels(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            players = list(pool.map(self.registry.create, (f"Player {n}" for n in range(12))))
        keys = {self.registry.get_code(player.id) for player in players}
        self.assertEqual(len(keys), len(players))
        self.assertEqual(set(players), set(self.registry.list_clients()))
        for name in (" PLAYER 1 ", "x"*81, "device\nname", ""):
            with self.assertRaises(ValueError):
                self.registry.create(name)
        self.assertEqual(len(self.registry.list_clients()), 12)


class ClientWindowTests(unittest.TestCase):
    def test_pair_copy_revoke_and_resume(self):
        import tkinter as tk
        from unittest.mock import MagicMock
        import app

        try:
            ui = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
        ui.withdraw()
        # Collect Tk callback cycles on the main thread after destroying the root.
        self.addCleanup(gc.collect)
        self.addCleanup(ui.destroy)
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "data_dir", return_value=Path(tmp)):
            window = app.Window(ui)
            with patch.object(app.simpledialog, "askstring", return_value="Guest"):
                window.change_client("add")
            guest, = window.registry.list_clients()
            key = window.registry.get_code(guest.id)
            self.assertEqual(window.client_code.get(), key)
            window.client_address.set("10.20.30.40:5000")
            with patch.object(ui, "clipboard_clear"), patch.object(ui, "clipboard_append", MagicMock()) as copied:
                window.copy_client()
                self.assertIn(key, copied.call_args.args[0])
                self.assertIn("10.20.30.40:5000", copied.call_args.args[0])
            window.change_client("revoke")
            self.assertTrue(window.copy_pairing.instate(["disabled"]))
            window.change_client("rotate")
            self.assertNotEqual(window.client_code.get(), key)
            self.assertEqual(window.registry.authenticate(window.client_code.get()), guest)
