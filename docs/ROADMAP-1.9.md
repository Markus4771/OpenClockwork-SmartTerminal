# SmartTerminal 1.9 – Roadmap

## Bestätigter Teststand
- Original OpenClockwork 2.6.0, keine Änderungen an dessen Quellcode oder Datenbank.
- Raspberry Pi mit lokaler Zentralverwaltung 1.8.0-dev, HTTPS über Nginx, NFC-Registrierung, Mitarbeiterzuordnung und PIN-Buchung getestet.
- Chromium-Passwortmanager per verwalteter Richtlinie deaktiviert und getestet.

## Entwicklung
1. Gemeinsame Administration für Einzelterminal und optionalen Zentralbetrieb.
2. Terminalverwaltung: Schlüsselrotation, Bearbeiten, Sperren, Löschen mit Referenzprüfung, letzter Kontakt. Kartenverwaltung und konkrete Registrierungsfehler.
3. TLS-Ablaufwarnungen auf Übersicht und Sicherheitsseite; privilegierte, eng begrenzte Erneuerung mit Sicherung, Prüfung und Rollback. LAN- und Loopback-SAN erhalten.
4. HTTPS zur originalen OpenClockwork-API vor Speicherung oder automatischer Übertragung von Mitarbeiter-PINs.
5. Freiwillig hinterlegte, verschlüsselt gespeicherte PINs mit getrenntem Schlüssel, Zugriffsschutz und ohne Protokollierung von Geheimnissen.
6. Automatische Buchung über Original-API, nur bei eindeutiger Aktion, einmal pro Kartenauflegen, keine unkontrollierten Wiederholungen bei unklarem Ergebnis.
7. Tests, Installationsskripte einschließlich Chromium-Richtlinien und Dokumentation.
8. Alten Zentraldienst nach Sicherung und erfolgreichem Test deaktivieren.

## Risiken
Statische Karten-UIDs sind kopierbar; keine kryptografische Kartenauthentifizierung. Wiederherstellbar gespeicherte PINs bleiben ein Sicherheitsrisiko. Kein produktiver Einsatz der automatischen Buchung ohne Sicherheitsprüfung.

## Backlog
Siehe BACKLOG-TLS-EMAIL.md.

Alle Entwicklungspunkte sind geplant, nicht als implementiert zu verstehen.
