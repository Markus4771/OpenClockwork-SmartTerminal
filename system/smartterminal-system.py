#!/usr/bin/python3
"""Root-owned socket-activated helper; accepts only NFC autostart actions."""
import socket
import struct
import pwd
import subprocess
import json

def main():
    conn = socket.socket(fileno=0)
    conn.settimeout(5)
    _, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != pwd.getpwnam("smartterminal").pw_uid:
        return
    try:
        request = b""
        while b"\n" not in request and len(request) < 32:
            chunk = conn.recv(32 - len(request))
            if not chunk:
                break
            request += chunk
        actions = {b"enable\n": "enable", b"disable\n": "disable"}
        if request == b"logs\n":
            p = subprocess.run(["/usr/bin/journalctl", "--unit=smartterminal-nfc.service",
                                "--lines=50", "--no-pager", "--output=short-iso"],
                               capture_output=True, text=True, timeout=15)
            result = {"returncode": p.returncode, "stderr": p.stderr[:1000], "stdout": p.stdout[-12000:]}
        elif request not in actions:
            result = {"returncode": 1, "stderr": "Invalid action"}
        else:
            p = subprocess.run(["/usr/bin/systemctl", "--no-ask-password", actions[request],
                                "smartterminal-nfc.service"], capture_output=True, text=True, timeout=15)
            result = {"returncode": p.returncode, "stderr": p.stderr[:1000]}
    except (OSError, subprocess.TimeoutExpired):
        result = {"returncode": 1, "stderr": "Helper timeout or I/O error"}
    conn.sendall(json.dumps(result).encode() + b"\n")

if __name__ == "__main__":
    main()
