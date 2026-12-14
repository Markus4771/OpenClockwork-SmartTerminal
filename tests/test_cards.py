import tempfile
import unittest
from pathlib import Path
from app.plugins.cards import register, list_cards, change_card, verified_uid


class CardRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "cards.sqlite3"

    def add(self):
        return register("04 AB CD EF", "04abcdef", "Test", self.db)

    def test_empty(self):
        self.assertEqual(list_cards(self.db), [])

    def test_registration(self):
        card_id = self.add()
        card = list_cards(self.db)[0]
        self.assertEqual((card["id"], card["uid"], card["name"], card["enabled"]),
                         (card_id, "04ABCDEF", "Test", 1))

    def test_duplicate(self):
        self.add()
        with self.assertRaisesRegex(ValueError, "bereits registriert"):
            self.add()
        self.assertEqual(len(list_cards(self.db)), 1)

    def test_random(self):
        with self.assertRaises(ValueError):
            verified_uid("08ABCDEF", "08ABCDEF")

    def test_changed(self):
        with self.assertRaises(ValueError):
            verified_uid("04ABCDEF", "04ABCDEE")

    def test_invalid_uid(self):
        for uid in ("", "ABC", "ZZZZZZZZ", "04"):
            with self.subTest(uid=uid), self.assertRaises(ValueError):
                verified_uid(uid, uid)

    def test_invalid_name(self):
        for name in (" ", "x"*121):
            with self.assertRaises(ValueError):
                register("04ABCDEF", "04ABCDEF", name, self.db)
        self.assertEqual(list_cards(self.db), [])

    def test_disable_enable(self):
        card_id = self.add()
        change_card(card_id, "disable", self.db)
        self.assertEqual(list_cards(self.db)[0]["enabled"], 0)
        change_card(card_id, "enable", self.db)
        self.assertEqual(list_cards(self.db)[0]["enabled"], 1)

    def test_delete(self):
        change_card(self.add(), "delete", self.db)
        self.assertEqual(list_cards(self.db), [])

    def test_unknown_card(self):
        with self.assertRaises(ValueError):
            change_card(999, "disable", self.db)

    def test_invalid_action(self):
        card_id = self.add()
        with self.assertRaises(ValueError):
            change_card(card_id, "unknown", self.db)
        self.assertEqual(list_cards(self.db)[0]["enabled"], 1)


if __name__ == "__main__":
    unittest.main()
