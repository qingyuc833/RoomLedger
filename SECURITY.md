# Security and privacy

RoomLedger is an embedded library for a trusted host process. Room IDs partition memory. The host authenticates speakers, checks room membership and decides which operations a user may perform. A process with direct access to the SQLite file can read or change it.

## Reporting a concern

Use private vulnerability reporting on the project hosting service if enabled, or contact the repository owner privately. If neither is available, open a minimal public request for a private contact channel. Do not include reproduction details, credentials, user data or real database files in that request.

In a private report, include the version, Python and SQLite versions, expected behavior and an example with synthetic data. The current development line is the focus for fixes.

## Deployment boundaries

- Treat messages, evidence, prompts and model outputs as untrusted data. Keep access controls outside the model. Never expose the replay command as a network endpoint.
- Restrict database access and protect backups separately. The database and CLI output can contain verbatim personal details. Use opaque identifiers. The hashes used to prevent replay can be guessed for short IDs.
- Register every person and dependency that must participate in deletion. Explicitly record hard provenance links. Audit external copies and cached responses separately.
- The optional callback sees message content and selected identities. Use local processing or obtain appropriate authorization before sending data to another provider.

See the [storage contract](docs/guide.md) for deletion semantics and limitations.
