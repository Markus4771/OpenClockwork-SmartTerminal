"""Plugin foundation: trusted built-in catalog, no dynamic code loading."""
from dataclasses import dataclass
from typing import Protocol

API_VERSION = 1

@dataclass(frozen=True)
class Plugin:
    id: str
    name: str
    kind: str
    status: str

class IdentificationProvider(Protocol):
    """Providers identify through a trusted backend; never book directly."""
    def identify(self, personal_no: str, pin: str) -> dict: ...

PLUGINS = (
    Plugin("pin", "PIN", "Authentifizierung", "Aktiv (bestehender Kern)"),
    Plugin("simulator", "Simulator", "Test", "Vorhanden (Demo-Modus)"),
    Plugin("rfid_hid", "RFID USB-HID", "Lesegerät", "Geplant"),
    Plugin("nfc_pcsc", "NFC PC/SC", "Lesegerät", "Geplant"),
    Plugin("camera", "Kamera / QR-Code", "Lesegerät", "Geplant"),
    Plugin("wifi", "WLAN", "Standortsignal", "Geplant"),
    Plugin("bluetooth", "Bluetooth", "Standortsignal", "Geplant"),
    Plugin("mqtt", "MQTT", "Integration", "Geplant"),
)

def catalog():
    return PLUGINS
