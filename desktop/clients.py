"""Persistent pairing identities assigned by the companion host."""

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import hashlib
import secrets
import sqlite3
import uuid


@dataclass(frozen=True)
class Client:
    id: str
    name: str
    active: bool = True


class ClientRegistry:
    def __init__(self, root, primary_key):
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "clients.sqlite3"
        self.primary_key = primary_key
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS clients (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    label_key TEXT NOT NULL UNIQUE,
                    code TEXT UNIQUE
                );
                CREATE TABLE IF NOT EXISTS issued_codes (digest TEXT PRIMARY KEY);
            """)

    def list_clients(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT id, name, code IS NOT NULL FROM clients ORDER BY label_key")
            return [Client(identity, name, bool(active)) for identity, name, active in rows]

    def authenticate(self, key):
        if not isinstance(key, str) or len(key) != 16 or not key.isascii() or not key.isdecimal() or key == self.primary_key:
            return None
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT id, name FROM clients WHERE code=?", (key,)).fetchone()
            return Client(*row) if row else None

    def _issue_code(self, db):
        while True:
            code = f"{secrets.randbelow(10**16):016d}"
            if code != self.primary_key:
                digest = hashlib.sha256(code.encode("ascii")).hexdigest()
                issued = db.execute("INSERT INTO issued_codes VALUES (?) ON CONFLICT DO NOTHING", (digest,))
                if issued.rowcount:
                    return code

    def create(self, name):
        name = name.strip()
        if not name or len(name) > 80 or not name.isprintable():
            raise ValueError("Enter a client name of up to 80 printable characters.")
        identity = uuid.uuid4().hex
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            code = self._issue_code(db)
            try:
                db.execute("INSERT INTO clients VALUES (?,?,?,?)", (identity, name, name.casefold(), code))
            except sqlite3.IntegrityError as exc:
                raise ValueError("There is already a client with that name.") from exc
        return Client(identity, name)

    def get_code(self, identity):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT code FROM clients WHERE id=?", (identity,)).fetchone()
        return row[0] if row else None

    def rotate(self, identity):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            code = self._issue_code(db)
            result = db.execute("UPDATE clients SET code=? WHERE id=?", (code, identity))
            if not result.rowcount:
                raise ValueError("Choose a client to issue a pairing code.")
        return code

    def revoke(self, identity):
        with closing(sqlite3.connect(self.path)) as db, db:
            result = db.execute("UPDATE clients SET code=NULL WHERE id=?", (identity,))
            if not result.rowcount:
                raise ValueError("Choose a client to revoke access.")
