# PIN-less NFC booking

Goal: tap card, select allowed booking action, confirm, without employee PIN. Keep upstream OpenClockwork unmodified until a supported integration is available.

## Proposed upstream contract (not implemented)
- Explicit HR opt-in per terminal and revocable card credentials mapped to employees.
- Device-bound short-lived challenge and authenticated card proof; prefer cryptographic cards with challenge-response rather than static UID.
- If static UID is supported, explicitly label it lower assurance and require administrator opt-in.
- Server validates active employee, terminal, credential, challenge freshness, replay protection and rate limits before issuing existing short-lived booking grant.
- Existing booking endpoint remains responsible for allowed actions, schedules, location requirements, audit and idempotency.
- No stored employee PIN, direct database writes, fabricated QR sessions or administrator impersonation.
- Central SmartTerminal registry remains separate; define a supported credential synchronization or scoped trusted integration protocol with upstream maintainers.

## Acceptance tests
Valid card; unknown/revoked card; disabled terminal/employee; replay; expired challenge; incorrect proof; duplicate booking; pause actions; outage; manual PIN fallback. Test on isolated development database before production.

## Status
Current SmartTerminal supports NFC personnel-number prefill and manual PIN authentication. PIN-less booking is blocked on an upstream API contract. No production changes are required at this stage.
