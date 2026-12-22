import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock
import httpx
from app.plugins.central_nfc import check_card

class CentralNFCTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "central.json"
        self.path.write_text(json.dumps({"url": "https://example.test", "token": "x"*32}))
        self.factory = MagicMock()
        self.client = self.factory.return_value.__enter__.return_value

    def check(self, uid="01 02 03 04"):
        return check_card(uid, self.path, self.factory)

    def test_known(self):
        self.client.lookup.return_value = True
        self.assertEqual(self.check(), "recognized")
        self.client.lookup.assert_called_once_with("01020304")

    def test_unknown(self):
        self.client.lookup.return_value = False
        self.assertEqual(self.check(), "not_recognized")

    def test_random(self):
        self.assertEqual(self.check("08 01 02 03"), "unsupported")
        self.factory.assert_not_called()

    def test_empty(self):
        self.assertEqual(self.check(""), "unsupported")

    def test_missing_config(self):
        self.path.unlink()
        self.assertEqual(self.check(), "not_configured")

    def test_invalid_config(self):
        self.path.write_text("{")
        self.assertEqual(self.check(), "unavailable")

    def test_timeout(self):
        self.client.lookup.side_effect = httpx.ReadTimeout("timeout")
        self.assertEqual(self.check(), "unavailable")

    def test_denied(self):
        req = httpx.Request("POST", "https://example.test")
        self.client.lookup.side_effect = httpx.HTTPStatusError("denied", request=req, response=httpx.Response(403, request=req))
        self.assertEqual(self.check(), "terminal_denied")
