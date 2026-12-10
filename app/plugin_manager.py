"""Plugin foundation: trusted built-in catalog, no dynamic code loading."""
from dataclasses import dataclass
from typing import Protocol
from app.plugins.pin import PinPlugin, VERSION as PIN_VERSION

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
    Plugin("pin", "PIN", "Authentifizierung", "Implementiert (geschütztes PIN-Plugin)"),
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


def identification_provider(plugin_id, backend) -> IdentificationProvider:
    if plugin_id != "pin":
        raise ValueError("Identification provider unavailable")
    return PinPlugin(backend)

def pin_self_test():
    class FakeBackend:
        def identify(self, personal_no, pin):
            return {"personalNo": personal_no}
    provider = identification_provider("pin", FakeBackend())
    if provider.identify("00001", "12345678") != {"personalNo": "00001"}:
        return False
    try:
        provider.identify("00001", "123")
    except ValueError:
        return True
    return False
