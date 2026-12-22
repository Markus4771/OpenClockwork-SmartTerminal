import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.central_registry import Registry
from app.central_api import create_app

class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.registry = Registry(Path(temp.name)/"db.sqlite")
        self.ident, token = self.registry.provision_terminal("Test")
        self.token = token
        self.admin = {"Authorization": "Bearer "+"a"*32}
        self.terminal = {"Authorization": "Bearer "+token}
        self.client = TestClient(create_app(self.registry, "a"*32))
        self.addCleanup(self.client.close)
        self.body = {"first":"01020304","second":"01020304","name":"Testkarte"}

    def propose(self):
        return self.client.post("/api/terminal/enrollment", json=self.body, headers=self.terminal)

    def test_approval(self):
        response = self.propose()
        self.assertEqual(response.status_code,201)
        ident = response.json()["id"]
        self.assertFalse(self.registry.lookup(self.token,"01020304")["recognized"])
        self.assertEqual(self.client.post(f"/api/admin/enrollment/{ident}/approve",headers=self.admin).status_code,200)
        self.assertTrue(self.registry.lookup(self.token,"01020304")["recognized"])

    def test_reject(self):
        ident = self.propose().json()["id"]
        self.assertEqual(self.client.post(f"/api/admin/enrollment/{ident}/reject",headers=self.admin).status_code,200)
        self.assertFalse(self.registry.lookup(self.token,"01020304")["recognized"])

    def test_terminal_cannot_approve(self):
        ident = self.propose().json()["id"]
        self.assertEqual(self.client.post(f"/api/admin/enrollment/{ident}/approve",headers=self.terminal).status_code,403)

    def test_duplicate(self):
        self.assertEqual(self.propose().status_code,201)
        self.assertEqual(self.propose().status_code,400)

    def test_disabled_terminal(self):
        self.registry.set_enabled("terminal",self.ident,False)
        self.assertEqual(self.propose().status_code,403)

    def test_disabled_before_approval(self):
        ident = self.propose().json()["id"]
        self.registry.set_enabled("terminal",self.ident,False)
        self.assertEqual(self.client.post(f"/api/admin/enrollment/{ident}/approve",headers=self.admin).status_code,400)

    def test_changed_uid(self):
        self.body["second"]="01020305"
        self.assertEqual(self.propose().status_code,400)

    def test_pending_list_admin_only(self):
        self.propose()
        self.assertEqual(self.client.get("/api/admin/enrollment",headers=self.terminal).status_code,403)
        response=self.client.get("/api/admin/enrollment",headers=self.admin)
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.json()),1)
        self.assertNotIn("uid",response.json()[0])
