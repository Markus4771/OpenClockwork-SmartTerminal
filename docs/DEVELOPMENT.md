# Development preview

Python 3.11+.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-kiosk.txt
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765 locally. Demo: 00001 / 12345678. No real bookings. Restart resets demo state.

Live mode requires SMARTTERMINAL_MODE=live, OPENCLOCKWORK_URL and OPENCLOCKWORK_TOKEN_FILE (protected file containing a paired device token). HTTPS required by default. Live mode is untested; no geofence, pairing UI, offline booking or card authentication yet. Never expose the local kiosk port to the network. Do not use real employee credentials in demo mode.
