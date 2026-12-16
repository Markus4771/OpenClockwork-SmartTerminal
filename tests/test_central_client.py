import unittest
import httpx
from app.central_client import CentralClient

class ClientTests(unittest.TestCase):
    token = "a" * 43

    def client(self, handler):
        return CentralClient("https://central.example", self.token,
                             transport=httpx.MockTransport(handler))

    def test_http_rejected(self):
        with self.assertRaises(ValueError):
            CentralClient("http://central.example", self.token)

    def test_status(self):
        def handler(request):
            self.assertEqual(request.headers["Authorization"], "Bearer " + self.token)
            self.assertEqual(request.url.path, "/api/terminal/status")
            return httpx.Response(200, json={"id": 1, "name": "Pi"})
        with self.client(handler) as client:
            self.assertEqual(client.status(), {"id": 1, "name": "Pi"})

    def test_lookup(self):
        for recognized in (True, False):
            with self.client(lambda r: httpx.Response(200, json={"recognized": recognized})) as client:
                self.assertIs(client.lookup("AABBCCDD"), recognized)

    def test_revoked(self):
        with self.client(lambda r: httpx.Response(403)) as client:
            with self.assertRaises(httpx.HTTPStatusError):
                client.lookup("AABBCCDD")

    def test_redirect(self):
        with self.client(lambda r: httpx.Response(302, headers={"Location": "https://other.example"})) as client:
            with self.assertRaises(httpx.HTTPStatusError):
                client.status()

    def test_invalid_response(self):
        with self.client(lambda r: httpx.Response(200, json={"recognized": "true"})) as client:
            with self.assertRaises(ValueError):
                client.lookup("AABBCCDD")

if __name__ == "__main__":
    unittest.main()
