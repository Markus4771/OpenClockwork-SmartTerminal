# Lesegeräte-Diagnose

Die Administration bietet isolierte Tests für simulierte RFID-, NFC-, QR-, WLAN- und Bluetooth-Ereignisse. Diese Tests erzeugen keine Buchungen.

USB-HID: Das Eingabefeld im Browser fokussieren und eine Testkarte lesen. Ein Tastaturleser muss am Gerät angeschlossen sein, auf dem der Browser läuft. Die Eingabevalidierung ist kein Nachweis echter Hardware oder einer Mitarbeiteridentität.

PC/SC: Auf dem Terminalhost optional pcscd, libpcsclite-dev, swig, python3-dev und build-essential installieren. In der Projekt-venv pyscard installieren. USB-Leser bei Proxmox an die VM durchreichen. Der Test listet Leser auf, liest aber noch keine Karten.

Tests: .venv/bin/python -m unittest discover -s tests -p test_readers.py

Keine Karten-UID als alleinigen Identitätsnachweis verwenden. Serverunterstützung, sichere Kartenregistrierung und Widerruf sind Voraussetzung für produktive Kartenbuchungen. WLAN und Bluetooth sind lediglich Anwesenheitssignale. HTTP nur in isolierter Testumgebung; vor produktivem Betrieb TLS einrichten.
