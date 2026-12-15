import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.central_registry import Registry
from app.central_api import create_app

class CentralApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.registry = Registry(Path(temp.name)/"test.sqlite3")
        self.admin = {"Authorization":"Bearer "+"a"*48}
        self.client = TestClient(create_app(self.registry,"a"*48))
        self.addCleanup(self.client.close)
        self.card = self.registry.register_card("04ABCDEF","04ABCDEF","Test")
        self.terminal, token = self.registry.provision_terminal("Terminal")
        self.headers = {"Authorization":"Bearer "+token}

    def test_health(self):
        self.assertEqual(self.client.get("/health").status_code,200)

    def test_missing_auth(self):
        self.assertEqual(self.client.get("/api/admin/cards").status_code,401)

    def test_terminal_cannot_admin(self):
        self.assertEqual(self.client.get("/api/admin/cards",headers=self.headers).status_code,403)

    def test_admin_list(self):
        response = self.client.get("/api/admin/cards",headers=self.admin)
        self.assertEqual(response.status_code,200)
        self.assertNotIn("uid",response.json()[0])

    def test_lookup(self):
        response = self.client.post("/api/terminal/lookup",headers=self.headers,json={"uid":"04ABCDEF"})
        self.assertEqual(response.json(),{"recognized":True})

    def test_admin_not_terminal(self):
        response = self.client.post("/api/terminal/lookup",headers=self.admin,json={"uid":"04ABCDEF"})
        self.assertEqual(response.status_code,403)

    def test_revocation(self):
        response = self.client.patch(f"/api/admin/terminals/{self.terminal}",headers=self.admin,json={"enabled":False})
        self.assertEqual(response.status_code,200)
        response = self.client.post("/api/terminal/lookup",headers=self.headers,json={"uid":"04ABCDEF"})
        self.assertEqual(response.status_code,403)

    def test_card_disable(self):
        self.assertEqual(self.client.patch(f"/api/admin/cards/{self.card}",headers=self.admin,json={"enabled":False}).status_code,200)
        self.assertEqual(self.client.post("/api/terminal/lookup",headers=self.headers,json={"uid":"04ABCDEF"}).json(),{"recognized":False})

    def test_provision(self):
        response = self.client.post("/api/admin/terminals",headers=self.admin,json={"name":"Second"})
        self.assertEqual(response.status_code,201)
        self.assertIn("token",response.json())
        self.assertNotIn("token",self.client.get("/api/admin/terminals",headers=self.admin).json()[0])

    def test_register(self):
        response = self.client.post("/api/admin/cards",headers=self.admin,json={"first":"04AABBCC","second":"04AABBCC","name":"Second"})
        self.assertEqual(response.status_code,201)

if __name__ == "__main__":
    unittest.main()
