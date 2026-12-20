# Roadmap

- 0.1.0 (implemented): local inventory API, persistence, stock ledger, validation, tests.
- 0.2.0 (implemented): React/TypeScript dashboard, inventory table, search, stock movement forms.
- 0.3.0 (implemented): path-based storage hierarchy, catalog specifications, PDF attachment, QR labels, low-stock thresholds, atomic CSV exchange and SQLite backup/recovery.
- 0.4.0: image identification candidates with confidence and human verification.
- 0.5.0: provenance-linked datasheets and verified pinouts.
- 0.6.0: electrical compatibility checks; unknown specifications fail closed.
- 0.7.0: project suggestions, bill of materials, reservations.
- 0.8.0: firmware workspace, simulation and serial diagnostics.
- 0.9.0: authenticated JARVIS bridge and deployment.
- 1.0.0: integrated platform, backup/restore drills and security acceptance.
- 2.0.0: interactive table/projector integration.

## Architecture boundaries
Lab Manager owns components and stock. JARVIS consumes verified inventory data and presents suggestions. Never automatically energize hardware or assert pinouts based on visual similarity. Authentication, migrations, observability and deployment hardening are prerequisites for shared server access. The current schema intentionally has no deletion endpoint: stock history must remain intact.
