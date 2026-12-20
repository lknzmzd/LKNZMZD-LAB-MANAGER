# v0.3.0 — Catalog and recovery

## Upgrade from v0.1/v0.2

1. Stop the application and take a backup of the existing database (and any associated SQLite WAL/SHM files if present); keep the original copy safe.
2. Pull the new main branch, install Python requirements, run `npm ci` and `npm run build` in frontend.
3. Restart the backend against the same LAB_DB_PATH. Startup performs an additive, transactional schema migration (user_version 3). Existing record IDs, quantities, timestamps and movement history are preserved. New specifications/PDF names are initially empty and thresholds are zero.
4. Verify the record and total-unit counts, and download a v0.3 backup.

Do not run an older version against a migrated database; restore the pre-upgrade copy for rollback. Newer schema versions are rejected by startup.

## Storage, stock and documentation

Enter slash-separated storage paths, such as `Lab/Shelf A/Drawer 2`. The sidebar builds a hierarchy from occupied component locations; branches group paths, and recorded leaves filter exact locations. Existing names are preserved. There is no independent empty-location registry yet.

A threshold of zero disables the alert. For a positive threshold, the record is flagged when quantity is less than or equal to that threshold (including zero). Out-of-stock counts remain separate. This is a local dashboard indicator, not an email or purchasing automation.

Specifications are user-entered notes, not AI-verified electrical data. Record values, units, part revision and source. Attach one manufacturer PDF per component (10 MiB maximum); upload validation checks filename, declared MIME type, size and basic PDF markers but cannot guarantee file authenticity or safety. Files are downloaded as attachments rather than rendered in the application. File replacement or removal is deliberate; backups capture the current attachment.

The QR label encodes `LKNZMZD-LAB:<component UUID>`, not a web URL. It remains stable when names and locations change. Use a keyboard-mode scanner focused in the search box, or paste the decoded identifier. Print the label using the print control, or download only the QR bitmap. Printed text may become stale when a component moves; reprint if needed. No camera scanning or external QR service is used.

## CSV exchange

Use the dashboard template or catalog export. Header order is:

`name,category,manufacturer,part_number,location,notes,specifications,low_stock_threshold,initial_quantity`

- UTF-8 CSV (optional BOM), up to 5 MiB and 1,000 data records per import.
- Name and category are required. Quantities/thresholds are whole numbers from 0 to 1,000,000,000.
- Initial quantity is an audited stock movement, not an overwrite.
- Import rejects duplicate identities (trimmed, case-folded name, category, manufacturer, part number, location) within the file or against existing records. No existing records are edited. Preview does not mutate data, and commit revalidates duplicates under a write transaction. Any validation/conflict rolls back the entire import.
- Export includes current quantity in initial_quantity for importing to a *different, empty* catalog. It omits record IDs, PDFs and movement history. Large exports may require splitting before import.
- Text that begins with formula-like prefixes or an apostrophe is escaped with an apostrophe on export; the importer reverses that specific escaping. This reduces formula injection risk but is not a guarantee of safe spreadsheet evaluation; avoid enabling macros or accepting untrusted formulas.

## Backup and recovery

Download a full SQLite snapshot from the dashboard. Store it privately; it contains the inventory, locations, original IDs, specifications, transaction history and actual PDF bytes. Do not upload backups to the public repository. Keep multiple copies and periodically test restore.

Restore is offline and intentionally **never overwrites** an existing destination. Stop the backend first. From the repository directory, on Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m lab_manager.restore "C:\path\lab-backup.sqlite3" "data\recovered.sqlite3"
$env:LAB_DB_PATH = "data\recovered.sqlite3"
.\.venv\Scripts\python.exe -m uvicorn lab_manager.api:app --host 127.0.0.1 --port 8000
```

On Linux use `.venv/bin/python` and set `LAB_DB_PATH=data/recovered.sqlite3` in the environment. The recovery command verifies SQLite integrity, schema version and foreign-key references before copying. Use a fresh destination every time. Inspect quantities, history and attachments before using recovered data as the active database. An imported CSV is not a database restore.

## Deployment boundary

Localhost only. No account system or multi-user authorization exists. Do not expose the API, datasheets, QR search or backup route publicly or on the LAN. Cross-origin checks are additional defense, not access control.

## Optional browser smoke test

After building the dashboard, install Playwright separately in a development environment (`python -m pip install playwright`; `python -m playwright install chromium`), then run `python -m scripts.browser_smoke` from the repository root. It uses a temporary database and real ASGI routes in Chromium; no personal records are touched. Set LAB_CHROMIUM_PATH to an installed Chromium executable if needed. LAB_SMOKE_SCREENSHOTS optionally specifies a local screenshot directory. The test checks print-layout isolation, not physical printer output.
