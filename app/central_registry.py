"""Central registry storage only; no authentication of employees or bookings."""
import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from app.plugins.cards import verified_uid

VERSION = "1.9.0-dev"


class Registry:
    def __init__(self, path):
        self.path = path
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS central_cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1))
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS card_assignments (
                card_id INTEGER PRIMARY KEY,
                personal_no TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS terminals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL, token_hash TEXT UNIQUE NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1))
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS terminal_contacts (
                terminal_id INTEGER PRIMARY KEY, last_seen INTEGER NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS enrollment (
                id INTEGER PRIMARY KEY AUTOINCREMENT, terminal_id INTEGER NOT NULL,
                uid TEXT NOT NULL, name TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(terminal_id, uid)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY, action TEXT NOT NULL,
                target INTEGER NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )""")

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @staticmethod
    def name(value):
        value = value.strip()
        if not 1 <= len(value) <= 120:
            raise ValueError("Invalid name")
        return value

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def audit(db, action, target):
        db.execute("INSERT INTO audit(action,target) VALUES (?,?)", (action,target))

    def register_card(self, first, second, name):
        uid = verified_uid(first, second)
        with self.transaction() as db:
            try:
                ident = db.execute("INSERT INTO central_cards(uid,name) VALUES (?,?)",
                                   (uid,self.name(name))).lastrowid
            except sqlite3.IntegrityError as exc:
                raise ValueError("Duplicate card") from exc
            self.audit(db, "card.register", ident)
            return ident

    def provision_terminal(self, name):
        token = secrets.token_urlsafe(32)
        with self.transaction() as db:
            try:
                ident = db.execute("INSERT INTO terminals(name,token_hash) VALUES (?,?)",
                                   (self.name(name),self.digest(token))).lastrowid
            except sqlite3.IntegrityError as exc:
                raise ValueError("Duplicate terminal") from exc
            self.audit(db, "terminal.provision", ident)
            return ident, token

    def set_enabled(self, kind, ident, enabled):
        if kind not in ("card","terminal") or type(enabled) is not bool:
            raise ValueError("Invalid action")
        sql = ("UPDATE central_cards SET enabled=? WHERE id=?" if kind == "card"
               else "UPDATE terminals SET enabled=? WHERE id=?")
        with self.transaction() as db:
            if db.execute(sql,(int(enabled),ident)).rowcount != 1:
                raise ValueError("Unknown record")
            self.audit(db, kind + (".enable" if enabled else ".disable"), ident)

    def terminal_status(self, token):
        if not isinstance(token, str) or not 1 <= len(token) <= 128:
            raise PermissionError("Invalid terminal")
        with self.transaction() as db:
            row = db.execute("SELECT id,name FROM terminals WHERE token_hash=? AND enabled=1",
                             (self.digest(token),)).fetchone()
            if row is None:
                raise PermissionError("Invalid terminal")
            db.execute("INSERT INTO terminal_contacts(terminal_id,last_seen) VALUES (?,unixepoch()) ON CONFLICT(terminal_id) DO UPDATE SET last_seen=excluded.last_seen", (row["id"],))
            return dict(row)

    def delete_terminal(self, ident):
        with self.transaction() as db:
            row = db.execute("SELECT enabled FROM terminals WHERE id=?", (ident,)).fetchone()
            if row is None or row["enabled"]:
                raise ValueError("Terminal muss vorhanden und gesperrt sein")
            if db.execute("SELECT 1 FROM enrollment WHERE terminal_id=?", (ident,)).fetchone():
                raise ValueError("Offene Kartenregistrierungen zuerst bearbeiten")
            db.execute("DELETE FROM terminal_contacts WHERE terminal_id=?", (ident,))
            db.execute("DELETE FROM terminals WHERE id=?", (ident,))
            self.audit(db, "terminal.delete", ident)

    def rename_terminal(self, ident, name):
        name = self.name(name)
        with self.transaction() as db:
            try:
                if db.execute("UPDATE terminals SET name=? WHERE id=?", (name, ident)).rowcount != 1:
                    raise ValueError("Unknown terminal")
            except sqlite3.IntegrityError as exc:
                raise ValueError("Duplicate terminal") from exc
            self.audit(db, "terminal.rename", ident)

    def rotate_terminal(self, ident):
        token = secrets.token_urlsafe(32)
        with self.transaction() as db:
            if db.execute("UPDATE terminals SET token_hash=? WHERE id=?",
                          (self.digest(token), ident)).rowcount != 1:
                raise ValueError("Unknown terminal")
            db.execute("DELETE FROM terminal_contacts WHERE terminal_id=?", (ident,))
            self.audit(db, "terminal.rotate", ident)
        return token

    def lookup(self, token, uid):
        if not isinstance(token,str) or not 1 <= len(token) <= 128:
            raise PermissionError("Invalid terminal")
        with self.transaction() as db:
            terminal = db.execute("SELECT id FROM terminals WHERE token_hash=? AND enabled=1",
                                  (self.digest(token),)).fetchone()
            if terminal is None:
                raise PermissionError("Invalid terminal")
            try:
                uid = verified_uid(uid,uid)
            except ValueError:
                return {"recognized": False}
            card = db.execute("SELECT id FROM central_cards WHERE uid=? AND enabled=1",
                              (uid,)).fetchone()
            return {"recognized": card is not None}

    def propose(self, token, first, second, name):
        uid = verified_uid(first, second)
        name = self.name(name)
        with self.transaction() as db:
            terminal = db.execute("SELECT id FROM terminals WHERE token_hash=? AND enabled=1",
                                  (self.digest(token),)).fetchone()
            if terminal is None:
                raise PermissionError("Invalid terminal")
            if db.execute("SELECT 1 FROM central_cards WHERE uid=?", (uid,)).fetchone():
                raise ValueError("Card already registered")
            if db.execute("SELECT count(*) FROM enrollment WHERE terminal_id=?", (terminal["id"],)).fetchone()[0] >= 20:
                raise ValueError("Pending request limit reached")
            try:
                ident = db.execute("INSERT INTO enrollment(terminal_id,uid,name) VALUES (?,?,?)",
                                   (terminal["id"],uid,name)).lastrowid
            except sqlite3.IntegrityError as exc:
                raise ValueError("Request already pending") from exc
            self.audit(db, "enrollment.propose", ident)
            return ident

    def decide(self, ident, approve):
        with self.transaction() as db:
            row = db.execute("SELECT * FROM enrollment WHERE id=?", (ident,)).fetchone()
            if row is None:
                raise ValueError("Unknown request")
            if approve:
                if not db.execute("SELECT 1 FROM terminals WHERE id=? AND enabled=1", (row["terminal_id"],)).fetchone():
                    raise ValueError("Terminal disabled")
                try:
                    card = db.execute("INSERT INTO central_cards(uid,name) VALUES (?,?)",
                                      (row["uid"],row["name"])).lastrowid
                except sqlite3.IntegrityError as exc:
                    raise ValueError("Card already registered") from exc
                self.audit(db, "card.register", card)
            db.execute("DELETE FROM enrollment WHERE id=?", (ident,))
            self.audit(db, "enrollment.approve" if approve else "enrollment.reject", ident)

    def assign_card(self, ident, personal_no):
        if personal_no is not None:
            if not isinstance(personal_no, str) or not 1 <= len(personal_no) <= 64 or not personal_no.isascii() or not personal_no.isdigit():
                raise ValueError("Invalid personnel number")
        with self.transaction() as db:
            if not db.execute("SELECT 1 FROM central_cards WHERE id=?", (ident,)).fetchone():
                raise ValueError("Unknown card")
            if personal_no is None:
                db.execute("DELETE FROM card_assignments WHERE card_id=?", (ident,))
            else:
                db.execute("INSERT INTO card_assignments(card_id,personal_no) VALUES (?,?) ON CONFLICT(card_id) DO UPDATE SET personal_no=excluded.personal_no", (ident,personal_no))
            self.audit(db, "card.unassign" if personal_no is None else "card.assign", ident)

    def identify_card(self, token, uid):
        with self.transaction() as db:
            if not db.execute("SELECT 1 FROM terminals WHERE token_hash=? AND enabled=1", (self.digest(token),)).fetchone():
                raise PermissionError("Invalid terminal")
            uid = verified_uid(uid, uid)
            row = db.execute("SELECT a.personal_no FROM central_cards c LEFT JOIN card_assignments a ON a.card_id=c.id WHERE c.uid=? AND c.enabled=1", (uid,)).fetchone()
            return {"recognized": row is not None, "personal_no": row["personal_no"] if row else None}
