# Central card registry — 1.6.0 design

Status: proposed architecture, not deployed.

## Boundaries

OpenClockwork remains unchanged. The central registry manages card identifiers and terminal access, not authentication or time bookings. PIN remains required. Card UID is not proof of identity.

## Deployment

Separate FastAPI service, initially SQLite on a single server with backups. No direct access to the OpenClockwork database. Existing local card registry remains independent until explicit migration. No automatic upload of existing cards.

## API design

- Administrator-only card registration, listing, enable, disable and deletion.
- Separate per-terminal revocable credentials, stored as hashes on the server.
- Authenticated terminal lookup of a presented UID, returning only the necessary status and later employee reference.
- TLS required before transmitting credentials or real card identifiers across hosts.
- Audit administrative changes without recording raw tokens or PINs.
- Deny unknown, disabled or revoked cards; fail closed when central service is unavailable. Existing PIN-only flow remains available.
- No offline card authorization in the initial release.

## Implementation sequence

1. Isolated central database and unit tests.
2. Administrator API and terminal provisioning with scoped credentials.
3. Terminal lookup API and revocation tests.
4. Administration UI and explicit migration workflow.
5. Terminal integration and multi-device tests.

Employee mapping and booking integration are later milestones. Stable UID checks remain necessary and do not establish cryptographic authenticity.
