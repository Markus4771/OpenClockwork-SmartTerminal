"""Online terminal API client for OpenClockwork 2.6.0."""
import httpx

class OpenClockwork:
    def __init__(self, base_url: str, device_token: str, *, allow_http: bool = False):
        if not base_url.startswith("https://") and not (allow_http and base_url.startswith("http://")):
            raise ValueError("HTTPS required outside explicit test mode")
        self.client = httpx.Client(base_url=base_url.rstrip("/") + "/api/",
            headers={"Authorization": "Bearer " + device_token}, timeout=10,
            follow_redirects=False, trust_env=False)

    def request(self, method, path, **kwargs):
        response = self.client.request(method, path, **kwargs)
        response.raise_for_status()
        return response.json()

    def kiosk(self):
        return self.request("GET", "terminals/kiosk")

    def identify(self, personal_no: str, pin: str):
        challenge = self.request("POST", "terminals/kiosk/challenge")
        return self.request("POST", "terminals/kiosk/identify", json={
            "method": "PIN", "challengePayload": challenge["payload"],
            "personalNo": personal_no, "pin": pin})

    def book(self, grant: str, action: str):
        if action not in {"clock-in", "clock-out", "pause-start", "pause-end"}:
            raise ValueError("Invalid booking action")
        return self.request("POST", "terminals/kiosk/book", json={"grant": grant, "action": action})

    def close(self):
        self.client.close()
