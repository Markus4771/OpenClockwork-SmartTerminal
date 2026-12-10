"""Local identification registry; never authenticates or books time."""
import sqlite3
import re
from contextlib import contextmanager
from pathlib import Path

VERSION = "1.5.0-dev"
DB = Path("/var/lib/smartterminal-admin/cards.sqlite3")

def verified_uid(first, second):
    values = [re.sub(r"\s+", "", value).upper() for value in (first, second)]
    if any(not re.fullmatch(r"(?:[0-9A-F]{2}){4,10}", v) for v in values):
        raise ValueError("Keine unterstützte Kartenkennung")
    if values[0] != values[1] or (len(values[0]) == 8 and values[0].startswith("08")):
        raise ValueError("Wechselnde oder möglicherweise zufällige Kartenkennung")
    return values[0]

@contextmanager
def connection(path=DB):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS cards (
                id INTEGER PRIMARY KEY,
                uid TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
            yield db
    finally:
        db.close()

def register(first, second, name, path=DB):
    uid = verified_uid(first, second)
    name = name.strip()
    if not 1 <= len(name) <= 120:
        raise ValueError("Ungültiger Kartenname")
    with connection(path) as db:
        try:
            return db.execute("INSERT INTO cards(uid,name) VALUES (?,?)", (uid,name)).lastrowid
        except sqlite3.IntegrityError as exc:
            raise ValueError("Karte bereits registriert") from exc

def list_cards(path=DB):
    with connection(path) as db:
        return [dict(row) for row in db.execute("SELECT * FROM cards ORDER BY id")]

def change_card(card_id, action, path=DB):
    with connection(path) as db:
        if action == "delete":
            result = db.execute("DELETE FROM cards WHERE id=?", (card_id,))
        elif action in ("enable", "disable"):
            result = db.execute("UPDATE cards SET enabled=? WHERE id=?", (int(action=="enable"),card_id))
        else:
            raise ValueError("Ungültige Aktion")
        if result.rowcount != 1:
            raise ValueError("Karte nicht gefunden")
