# Backlog: TLS-Zertifikatswarnungen per E-Mail

Status: Geplant, nicht implementiert.

- SMTP-Konfiguration in der Administration mit TLS, Empfänger und Testmail.
- Tägliche Prüfung der Zertifikatsgültigkeit; Warnungen 30, 7 und 1 Tag vor Ablauf sowie bei Ablauf.
- Benachrichtigung bei nicht lesbarem Zertifikat und fehlgeschlagener Erneuerung.
- Wiederholte Warnungen begrenzen; Versandstatus protokollieren, Fehler erneut versuchen.
- SMTP-Zugangsdaten geschützt speichern und niemals protokollieren.
- Lokale und zentrale Betriebsart berücksichtigen.
- Keine Änderungen an OpenClockwork.
