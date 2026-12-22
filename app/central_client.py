"""Independent central registry client; never authorizes time bookings."""
import ssl
from urllib.parse import urlsplit
import httpx

class CentralClient:
    def __init__(self, url, token, ca_file=None, transport=None):
        p = urlsplit(url)
        if (p.scheme != "https" or not p.hostname or p.username or p.password
                or p.path not in ("", "/") or p.query or p.fragment
                or any(ord(c) < 33 for c in url)):
            raise ValueError("HTTPS server origin required")
        if not isinstance(token, str) or not 32 <= len(token) <= 128 or not token.isascii() or not all(c.isalnum() or c in "-_" for c in token):
            raise ValueError("Invalid terminal token")
        context = ssl.create_default_context(cafile=ca_file)
        self.client = httpx.Client(base_url=url.rstrip("/"), verify=context,
            headers={"Authorization": "Bearer " + token}, timeout=5,
            follow_redirects=False, trust_env=False, transport=transport)

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def status(self):
        response = self.client.get("/api/terminal/status")
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or type(data.get("id")) is not int or not isinstance(data.get("name"), str):
            raise ValueError("Invalid terminal status")
        return {"id": data["id"], "name": data["name"]}

    def lookup(self, uid):
        response = self.client.post("/api/terminal/lookup", json={"uid": uid})
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or type(data.get("recognized")) is not bool:
            raise ValueError("Invalid lookup response")
        return data["recognized"]

    def propose(self, first, second, name):
        response = self.client.post("/api/terminal/enrollment",
                                    json={"first": first, "second": second, "name": name})
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or type(data.get("id")) is not int:
            raise ValueError("Invalid enrollment response")
        return data["id"]

    def identify_card(self, uid):
        response = self.client.post("/api/terminal/identify-card", json={"uid": uid})
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or type(data.get("recognized")) is not bool:
            raise ValueError("Invalid card response")
        number = data.get("personal_no")
        if number is not None and (not data["recognized"] or not isinstance(number, str) or not 1 <= len(number) <= 64 or not number.isascii() or not number.isdigit()):
            raise ValueError("Invalid personnel number")
        return {"recognized": data["recognized"], "personal_no": number}
