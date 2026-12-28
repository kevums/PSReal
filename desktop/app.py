"""PlayStation™ Real desktop companion for Morrowind HD."""

import ipaddress
import queue
import sqlite3
import sys
import threading
import tkinter as tk
import uuid
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk

from bridge import PORT
from clients import ClientRegistry
from runtime import lan_addresses, load_settings, run_service, save_settings
from setup_models import data_dir, install_defaults
from setup_voice import install_voice
from world_panel import WorldPanel


TITLE = "PlayStation™ Real"
PATHS = {
    "llama_cli": "llama-server", "model": "Conversation model (.gguf)",
    "whisper_cli": "Speech recognizer", "whisper_model": "Speech recognition model",
    "data_files": "Morrowind Data Files folder", "voice_map": "NPC voice map (.json)",
    "piper_cli": "Piper (optional)", "pocket_cli": "Pocket TTS (optional)",
}


class Window:
    def __init__(self, window):
        self.window = window
        self.root = data_dir()
        self.config = load_settings(self.root)
        self.registry = ClientRegistry(self.root, self.config["key"])
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.busy = None
        self.closing = False
        self.worker = None
        self.fields = {key: tk.StringVar(value=self.config[key]) for key in PATHS}
        self.profile = tk.StringVar(value=self.config["profile"])
        self.status = tk.StringVar(value="Offline")
        port_suffix = "" if self.config["port"] == PORT else f":{self.config['port']}"
        self.addresses = [ip + port_suffix for ip in lan_addresses()]
        self.connection = tk.StringVar(value=" · ".join(self.addresses)
                                      or "Connect this computer to the console’s network")
        self.detail = tk.StringVar(value="Start the companion, then enter the address and code in the PSReal tab on your PS3.")
        window.title(TITLE + " · Trail Guide (5.39)")
        window.minsize(620, 570)
        window.geometry("720x650")
        window.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(window)
        style.configure("Title.TLabel", font=("TkDefaultFont", 21, "bold"))
        shell = ttk.Frame(window, padding=(22, 16))
        shell.pack(fill="both", expand=True)
        title = ttk.Frame(shell)
        title.pack(fill="x", pady=(0, 14))
        ttk.Label(title, text=TITLE, style="Title.TLabel").pack(side="left")
        ttk.Label(title, textvariable=self.status).pack(side="right")
        tabs = ttk.Notebook(shell)
        tabs.pack(fill="both", expand=True)
        self.session = ttk.Frame(tabs, padding=14)
        self.clients = ttk.Frame(tabs, padding=14)
        self.setup = ttk.Frame(tabs, padding=14)
        tabs.add(self.session, text="Connection")
        tabs.add(self.clients, text="Clients")
        tabs.add(self.setup, text="Models & voice")
        self.world = WorldPanel(tabs,self.root)
        self.build_session()
        self.build_clients()
        self.build_setup()
        ttk.Label(shell, textvariable=self.detail, wraplength=640, justify="left").pack(fill="x", pady=(12, 0))
        self.window.after(100, self.drain)

    def build_session(self):
        page = self.session
        page.columnconfigure(1, weight=1)
        for row, title in enumerate(("Game", "Player profile", "Desktop address", "Local player code")):
            ttk.Label(page, text=title).grid(row=row, column=0, sticky="w", padx=(0, 16), pady=5)
        game = ttk.Combobox(page, state="readonly", values=["Morrowind HD"])
        game.current(0)
        game.grid(row=0, column=1, columnspan=2, sticky="ew")
        self.profile_list = ttk.Combobox(page, state="readonly", values=list(self.config["profiles"]), textvariable=self.profile)
        self.profile_list.grid(row=1, column=1, sticky="ew")
        self.add_profile = ttk.Button(page, text="New profile…", command=self.new_profile)
        self.add_profile.grid(row=1, column=2, padx=(8, 0))
        ttk.Label(page, textvariable=self.connection, wraplength=400).grid(row=2, column=1, columnspan=2, sticky="w")
        ttk.Label(page, text=self.config["key"], font=("TkFixedFont", 13, "bold")).grid(row=3, column=1, sticky="w")
        self.toggle = ttk.Button(page, text="Start companion", command=self.toggle_service)
        self.toggle.grid(row=4, column=0, columnspan=3, sticky="w", pady=(9, 16))
        ttk.Label(page, text="Current session").grid(row=5, column=0, columnspan=3, sticky="w")
        self.transcript = scrolledtext.ScrolledText(page, height=8, wrap="word", padx=10, pady=8, relief="flat", state="disabled")
        self.transcript.grid(row=6, column=0, columnspan=3, sticky="nsew", pady=(5, 0))
        self.transcript.tag_configure("speaker", font=("TkDefaultFont", 10, "bold"))
        page.rowconfigure(6, weight=1)

    def build_clients(self):
        page = self.clients
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        ttk.Label(page, text="Give each player their own code so NPCs remember them across visits.",
                  wraplength=550).grid(row=0, column=0, sticky="w", pady=(0, 10))
        self.client_list = ttk.Treeview(page, columns=("name", "access"), show="headings",
                                        selectmode="browse", height=5)
        self.client_list.heading("name", text="Player")
        self.client_list.heading("access", text="Access")
        self.client_list.column("name", width=230)
        self.client_list.column("access", width=95, stretch=False)
        self.client_list.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(page, orient="vertical", command=self.client_list.yview)
        self.client_list.configure(yscrollcommand=scroll.set)
        scroll.grid(row=1, column=1, sticky="ns")
        self.client_list.bind("<<TreeviewSelect>>", lambda event: self.show_client())
        actions = ttk.Frame(page)
        actions.grid(row=2, column=0, sticky="w", pady=(8, 12))
        ttk.Button(actions, text="Add client…", command=lambda: self.change_client("add")).pack(side="left")
        self.replace_code = ttk.Button(actions, text="Replace code", command=lambda: self.change_client("rotate"))
        self.replace_code.pack(side="left", padx=(6, 0))
        self.revoke_code = ttk.Button(actions, text="Revoke access", command=lambda: self.change_client("revoke"))
        self.revoke_code.pack(side="left", padx=(6, 0))

        details = ttk.Frame(page)
        details.grid(row=3, column=0, sticky="ew")
        details.columnconfigure(1, weight=1)
        self.client_address = tk.StringVar(value=self.config.get("client_address") or next(iter(self.addresses), ""))
        self.client_code = tk.StringVar()
        ttk.Label(details, text="Server address").grid(row=0, column=0, sticky="w", padx=(0, 12))
        ttk.Combobox(details, values=self.addresses, textvariable=self.client_address).grid(row=0, column=1, sticky="ew")
        ttk.Label(details, text="Client pairing code").grid(row=1, column=0, sticky="w", padx=(0, 12), pady=6)
        ttk.Entry(details, textvariable=self.client_code, state="readonly", font=("TkFixedFont", 12)).grid(
            row=1, column=1, sticky="ew", pady=6)
        self.copy_pairing = ttk.Button(details, text="Copy connection details", command=self.copy_client)
        self.copy_pairing.grid(row=2, column=1, sticky="w")
        ttk.Label(page, text="For a player on another network, enter the IPv4 address and port they can reach.",
                  wraplength=540).grid(row=4, column=0, sticky="w", pady=(10, 0))
        self.refresh_clients()

    def refresh_clients(self, identity=None):
        for item in self.client_list.get_children():
            self.client_list.delete(item)
        for client in self.registry.list_clients():
            self.client_list.insert("", "end", iid=client.id, values=(client.name, "Active" if client.active else "Revoked"))
        if identity and self.client_list.exists(identity):
            self.client_list.selection_set(identity)
            self.client_list.see(identity)
        self.show_client()

    def show_client(self):
        selection = self.client_list.selection()
        code = self.registry.get_code(selection[0]) if selection else None
        self.client_code.set(code or "")
        self.copy_pairing.state(["!disabled" if code else "disabled"])
        self.replace_code.configure(text="Replace code" if code else "Issue new code",
                                    state="normal" if selection else "disabled")
        self.revoke_code.state(["!disabled" if code else "disabled"])

    def change_client(self, action):
        selection = self.client_list.selection()
        try:
            if action == "add":
                name = simpledialog.askstring("Add client", "Player name on this host", parent=self.window)
                if name is None:
                    return
                client = self.registry.create(name)
                self.refresh_clients(client.id)
                self.detail.set(f"Copy the connection details for {client.name}.")
            elif selection:
                identity = selection[0]
                name = self.client_list.set(identity, "name")
                if action == "revoke":
                    self.registry.revoke(identity)
                    self.detail.set(f"Access revoked for {name}. Their NPC memories are saved.")
                else:
                    self.registry.rotate(identity)
                    self.detail.set(f"Share the new code with {name} to resume their conversations.")
                self.refresh_clients(identity)
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror(TITLE, str(exc), parent=self.window)

    def copy_client(self):
        selection = self.client_list.selection()
        if not selection:
            return
        identity = selection[0]
        code = self.registry.get_code(identity)
        if not code:
            self.refresh_clients(identity)
            return
        endpoint = self.client_address.get().strip()
        host, colon, port = endpoint.partition(":")
        try:
            ipaddress.IPv4Address(host)
            if colon and (not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535):
                raise ValueError
        except ValueError:
            messagebox.showerror(TITLE, "Enter a reachable IPv4 address with an optional port.", parent=self.window)
            return
        name = self.client_list.set(identity, "name")
        self.window.clipboard_clear()
        self.window.clipboard_append(f"{TITLE} · Morrowind HD\nPlayer  {name}\nServer  {endpoint}\nPairing code  {code}")
        self.detail.set(f"Connection details copied for {name}.")

    def build_setup(self):
        self.setup.columnconfigure(1, weight=1)
        self.buttons = []
        row = 0
        for key, label in PATHS.items():
            if key in ("llama_cli", "data_files"):
                text, action = (("Install starter model & speech recognition (1.3 GB)", "models") if key == "llama_cli"
                                else ("Install Morrowind voice synthesis", "voice"))
                button = ttk.Button(self.setup, text=text, command=lambda a=action: self.install(a))
                button.grid(row=row, column=0, columnspan=3, sticky="w", pady=(6, 8))
                self.buttons.append(button)
                row += 1
            ttk.Label(self.setup, text=label).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 12))
            field = ttk.Entry(self.setup, textvariable=self.fields[key])
            field.grid(row=row, column=1, sticky="ew")
            browse = ttk.Button(self.setup, text="Browse…", command=lambda k=key: self.select(k))
            browse.grid(row=row, column=2, padx=(6, 0))
            self.buttons.extend((field, browse))
            row += 1
        ttk.Label(self.setup, text="For the original voices, select the Data Files folder from your Morrowind installation.",
                  wraplength=540).grid(row=row, column=0, columnspan=3, sticky="w", pady=(12, 0))

    def select(self, key):
        picker = filedialog.askdirectory if key == "data_files" else filedialog.askopenfilename
        path = picker(parent=self.window, title=PATHS[key])
        if path:
            self.fields[key].set(path)

    def new_profile(self):
        name = simpledialog.askstring("New player profile", "Profile label (private to this computer)", parent=self.window)
        if not name or not name.strip():
            return
        name = name.strip()
        if len(name) > 80 or name in self.config["profiles"]:
            messagebox.showerror(TITLE, "Choose a unique label of up to 80 characters.", parent=self.window)
            return
        self.config["profiles"][name] = uuid.uuid4().hex
        self.profile_list.configure(values=list(self.config["profiles"]))
        self.profile.set(name)
        self.save()

    def save(self):
        self.config.update({k: var.get().strip() for k, var in self.fields.items()})
        self.config["profile"] = self.profile.get()
        address = self.client_address.get().strip()
        self.config["client_address"] = "" if address in self.addresses else address
        save_settings(self.root, self.config)

    def background(self, kind, callback):
        self.busy = kind
        self.stop = threading.Event()
        self.profile_list.configure(state="disabled")
        self.add_profile.state(["disabled"])
        for button in self.buttons:
            button.state(["disabled"])
        self.toggle.configure(text="Stop companion" if kind == "service" else "Start companion",
                              state="normal" if kind == "service" else "disabled")
        def execute():
            error = None
            try:
                callback()
            except Exception as exc:
                error = str(exc)
            finally:
                self.events.put(("done", error))
        self.worker = threading.Thread(target=execute, daemon=True)
        self.worker.start()

    def install(self, kind):
        self.status.set("Installing")
        self.detail.set("Preparing download…")
        def report(message):
            if self.stop.is_set():
                raise RuntimeError("Installation cancelled.")
            self.events.put(("progress", message))
        def fetch():
            values = install_defaults(self.root, report) if kind == "models" else {"voice_map": str(install_voice(self.root, report))}
            self.events.put(("installed", values))
        self.background("installation", fetch)

    def toggle_service(self):
        if self.busy == "service":
            self.stop.set()
            self.toggle.state(["disabled"])
            self.status.set("Stopping")
            return
        self.save()
        self.status.set("Loading model")
        self.detail.set("Starting the local model server…")
        self.transcript.configure(state="normal")
        self.transcript.delete("1.0", "end")
        self.transcript.configure(state="disabled")
        self.background("service", lambda: run_service(self.root, self.config, self.stop, lambda k, v: self.events.put((k, v))))

    def drain(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "done":
                self.busy = None
                self.status.set("Offline")
                self.profile_list.configure(state="readonly")
                self.add_profile.state(["!disabled"])
                for button in self.buttons:
                    button.state(["!disabled"])
                self.toggle.configure(text="Start companion", state="normal")
                if value:
                    self.detail.set(value)
                    if not self.closing:
                        messagebox.showerror(TITLE, value, parent=self.window)
                elif self.stop.is_set():
                    self.detail.set("Companion stopped.")
            elif kind == "installed":
                for key, path in value.items():
                    if path:
                        self.fields[key].set(path)
                self.save()
                self.detail.set("Installation complete.")
            elif kind == "ready":
                self.status.set("Listening")
                self.detail.set("Open PSReal on your console and test the connection.")
            elif kind == "restarting":
                self.status.set("Restarting model")
                self.detail.set(value)
            elif kind == "connection":
                self.status.set("Connected")
                self.detail.set(f"Connected · {value}")
            elif kind in ("progress", "warning"):
                self.detail.set(value)
            elif kind == "turn":
                player, npc, text, reply = value if len(value) == 4 else ("You", *value)
                self.status.set("Connected")
                self.detail.set(f"{npc.get('name') or npc['id']} · {npc.get('location') or 'Morrowind HD'}")
                self.transcript.configure(state="normal")
                for name, line in ((player, text), (npc.get("name") or npc["id"], reply)):
                    self.transcript.insert("end", name + "\n", "speaker")
                    self.transcript.insert("end", line + "\n\n")
                self.transcript.see("end")
                self.transcript.configure(state="disabled")
        if self.closing and self.busy is None:
            self.window.destroy()
        else:
            self.window.after(100, self.drain)

    def close(self):
        self.save()
        self.closing = True
        self.stop.set()
        if self.busy is None:
            self.window.destroy()
        else:
            self.status.set("Closing")


if __name__ == "__main__":
    window = tk.Tk()
    try:
        app = Window(window)
        if "--start-companion" in sys.argv:
            window.after(250, app.toggle_service)
    except (OSError, ValueError, sqlite3.Error) as error:
        messagebox.showerror(TITLE, str(error), parent=window)
        window.destroy()
    else:
        window.mainloop()
