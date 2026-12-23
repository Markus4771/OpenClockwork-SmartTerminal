"""Read-only monitoring of the certificate served by local Nginx."""
import ssl
import socket
import subprocess
from datetime import datetime, timezone

def certificate_status():
    try:
        # Inspection only: no credentials or application requests are sent.
        # An expired certificate must remain inspectable.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        with socket.create_connection(("127.0.0.1", 8443), timeout=3) as sock:
            with context.wrap_socket(sock, server_hostname="localhost") as tls:
                pem = ssl.DER_cert_to_PEM_cert(tls.getpeercert(binary_form=True))
        result = subprocess.run(
            ["/usr/bin/openssl", "x509", "-noout", "-subject", "-issuer", "-startdate", "-enddate", "-fingerprint", "-sha256"],
            input=pem, text=True, capture_output=True, timeout=3, check=True)
        values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        now = datetime.now(timezone.utc).timestamp()
        end = ssl.cert_time_to_seconds(values["notAfter"])
        start = ssl.cert_time_to_seconds(values["notBefore"])
        remaining = (end - now) / 86400
        if now < start:
            level, message = "error", "Zertifikat noch nicht gültig"
        elif remaining <= 0:
            level, message = "error", "Zertifikat abgelaufen"
        elif remaining <= 7:
            level, message = "error", "Dringend: Zertifikat läuft innerhalb von 7 Tagen ab"
        elif remaining <= 30:
            level, message = "warning", "Zertifikat läuft innerhalb von 30 Tagen ab"
        else:
            level, message = "ok", "Gültigkeitszeitraum in Ordnung"
        return level, {"Status": message, "Endpunkt": "127.0.0.1:8443",
            "Inhaber": values.get("subject", "-"), "Aussteller": values.get("issuer", "-"),
            "Gültig ab (UTC)": datetime.fromtimestamp(start, timezone.utc).strftime("%d.%m.%Y %H:%M"),
            "Gültig bis (UTC)": datetime.fromtimestamp(end, timezone.utc).strftime("%d.%m.%Y %H:%M"),
            "Restlaufzeit (Tage)": max(0, int(remaining)),
            "SHA-256": next((v for k,v in values.items() if "Fingerprint" in k), "-")}
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return "error", {"Status": "Lokales TLS-Zertifikat nicht abrufbar", "Endpunkt": "127.0.0.1:8443"}
