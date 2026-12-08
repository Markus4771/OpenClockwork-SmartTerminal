"""In-memory demo; never sends bookings to OpenClockwork."""
from datetime import datetime, timezone
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

class Simulator:
    def __init__(self):
        self.state = "absent"
        self.grants = {}
        self.lock = Lock()

    def identify(self, personal_no, pin):
        if personal_no != "00001" or pin != "12345678":
            raise ValueError("Invalid demo credentials")
        with self.lock:
            self.grants = {k:v for k,v in self.grants.items() if v[0] > monotonic()}
            grant = token_urlsafe(32)
            self.grants[grant] = (monotonic()+30, self.state)
            return {"grant":grant,"displayName":"Demo M.",
                    "action":"clock-in" if self.state=="absent" else "clock-out",
                    "pauseAction":{"working":"pause-start","paused":"pause-end"}.get(self.state),
                    "requiresLocation":False}

    def book(self, grant, action):
        with self.lock:
            record = self.grants.pop(grant, None)
            if not record or record[0] < monotonic() or record[1] != self.state:
                raise ValueError("Invalid or expired grant")
            transitions = {"absent":{"clock-in":"working"},
                "working":{"clock-out":"absent","pause-start":"paused"},
                "paused":{"pause-end":"working","clock-out":"absent"}}
            if action not in transitions[self.state]:
                raise ValueError("Invalid action")
            self.state = transitions[self.state][action]
            return {"code":"TERMINAL_BOOKED","action":action,
                    "bookedAt":datetime.now(timezone.utc).isoformat(),"receiptId":token_urlsafe(16)}
