import tempfile
import unittest
from pathlib import Path
from app.central_registry import Registry


class CentralRegistryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "central.sqlite3"
        self.registry = Registry(self.path)
        self.card = self.registry.register_card("04ABCDEF", "04ABCDEF", "Test")
        self.terminal, self.token = self.registry.provision_terminal("Terminal 1")

    def test_lookup(self):
        self.assertEqual(self.registry.lookup(self.token, "04 AB CD EF"), {"recognized": True})

    def test_unknown_card(self):
        self.assertFalse(self.registry.lookup(self.token, "04ABCDEE")["recognized"])

    def test_invalid_token(self):
        with self.assertRaises(PermissionError):
            self.registry.lookup("invalid", "04ABCDEF")

    def test_disabled_terminal(self):
        self.registry.set_enabled("terminal", self.terminal, False)
        with self.assertRaises(PermissionError):
            self.registry.lookup(self.token, "04ABCDEF")

    def test_disabled_card(self):
        self.registry.set_enabled("card", self.card, False)
        self.assertFalse(self.registry.lookup(self.token, "04ABCDEF")["recognized"])
        self.registry.set_enabled("card", self.card, True)
        self.assertTrue(self.registry.lookup(self.token, "04ABCDEF")["recognized"])

    def test_second_terminal(self):
        _, token = self.registry.provision_terminal("Terminal 2")
        self.assertNotEqual(token, self.token)
        self.assertTrue(self.registry.lookup(token, "04ABCDEF")["recognized"])

    def test_duplicate_card(self):
        with self.assertRaises(ValueError):
            self.registry.register_card("04ABCDEF", "04ABCDEF", "Other")

    def test_duplicate_terminal(self):
        with self.assertRaises(ValueError):
            self.registry.provision_terminal("Terminal 1")

    def test_random_uid(self):
        with self.assertRaises(ValueError):
            self.registry.register_card("08ABCDEF", "08ABCDEF", "Random")

    def test_persistence(self):
        self.assertTrue(Registry(self.path).lookup(self.token, "04ABCDEF")["recognized"])

    def test_token_not_stored_plain(self):
        with self.registry.transaction() as db:
            stored = db.execute("SELECT token_hash FROM terminals").fetchone()[0]
        self.assertNotEqual(stored, self.token)
        self.assertEqual(stored, self.registry.digest(self.token))

    def test_audit(self):
        self.registry.set_enabled("card", self.card, False)
        with self.registry.transaction() as db:
            actions = [row[0] for row in db.execute("SELECT action FROM audit ORDER BY id")]
        self.assertEqual(actions, ["card.register", "terminal.provision", "card.disable"])


if __name__ == "__main__":
    unittest.main()
