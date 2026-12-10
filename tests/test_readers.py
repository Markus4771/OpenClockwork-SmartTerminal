import unittest
from app.plugins.readers import SimulatorReader, HIDReader, self_test

class ReaderTests(unittest.TestCase):
    def test_self_test(self):
        self.assertTrue(self_test())

    def test_simulations(self):
        for kind in ("rfid", "nfc", "qr", "wifi", "bluetooth"):
            event = SimulatorReader().read(kind)
            self.assertTrue(event.simulated)
            self.assertEqual(event.kind, kind)

    def test_hid_preserves_leading_zeroes(self):
        self.assertEqual(HIDReader().read("000123").value, "000123")

    def test_invalid_input(self):
        for value in ("", "a b", "a"*129, "<script>"):
            with self.assertRaises(ValueError):
                HIDReader().read(value)
        with self.assertRaises(ValueError):
            SimulatorReader().read("unknown")
