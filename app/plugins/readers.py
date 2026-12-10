"""Diagnostic adapters only. No booking, credential mapping or network access."""
from dataclasses import dataclass
from typing import Protocol
import re

VERSION = "1.0.0"

@dataclass(frozen=True)
class ReadEvent:
    source: str
    kind: str
    value: str
    simulated: bool

class Reader(Protocol):
    def read(self, value: str) -> ReadEvent: ...

class SimulatorReader:
    def read(self, value: str) -> ReadEvent:
        if value not in {"rfid", "nfc", "qr", "wifi", "bluetooth"}:
            raise ValueError("Unknown simulation type")
        return ReadEvent("simulator", value, "TEST-" + value.upper() + "-001", True)

class HIDReader:
    def read(self, value: str) -> ReadEvent:
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
            raise ValueError("Invalid reader input")
        return ReadEvent("rfid_hid", "card", value, False)

def pcsc_devices():
    try:
        from smartcard.System import readers
    except ImportError:
        return "pyscard nicht installiert", []
    try:
        return "PC/SC erreichbar", [str(r) for r in readers()][:32]
    except Exception:
        return "PC/SC nicht erreichbar", []

def self_test():
    return (SimulatorReader().read("nfc").simulated
            and HIDReader().read("001234").value == "001234")
