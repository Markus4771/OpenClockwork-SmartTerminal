"""PIN provider; authentication only, no booking or credential storage."""
import re
from typing import Protocol

VERSION = "1.0.0"

class PinBackend(Protocol):
    def identify(self, personal_no: str, pin: str) -> dict: ...

class PinPlugin:
    def __init__(self, backend: PinBackend):
        self.backend = backend

    def identify(self, personal_no: str, pin: str) -> dict:
        if not isinstance(personal_no, str) or not 1 <= len(personal_no) <= 100:
            raise ValueError("Invalid personnel number")
        if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{8}", pin):
            raise ValueError("Invalid PIN")
        return self.backend.identify(personal_no, pin)
