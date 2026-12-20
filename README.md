# LKNZMZD Lab Manager
Version 0.3.0 — Component Catalog & Storage

Local-first inventory service for electronics and robotics. The inventory is the source of truth; JARVIS will consume a future authenticated API. No AI identification, hardware control or electrical compatibility claims are included.

## Quick start (Windows PowerShell, Python 3.12 + Node.js 22.13 or newer)

The dashboard is a React/TypeScript application compiled to static assets and served by the same local FastAPI process. It contains no sample or cloud data.
```powershell
git clone https://github.com/lknzmzd/LKNZMZD-LAB-MANAGER.git
cd LKNZMZD-LAB-MANAGER
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Push-Location frontend
npm ci
npm run build
Pop-Location
.\.venv\Scripts\python.exe -m uvicorn lab_manager.api:app --host 127.0.0.1 --port 8000
```
Open http://127.0.0.1:8000/ for the dashboard; http://127.0.0.1:8000/docs provides the interactive API. If the dashboard has not been built, the root redirects to API docs. Use a different port if occupied (the development proxy assumes port 8000).
Linux: use python3.12 -m venv .venv and .venv/bin/python instead.
Run backend tests: `python -m pytest -q` in the activated environment.
Run frontend checks from `frontend/`: `npm ci`, `npm test`, `npm run build`.
For frontend development, start the API on port 8000 then run `npm run dev` in `frontend/`. Open the URL printed by Vite.

## Dashboard
- Inventory overview totals are computed from the entire database, not the current page.
- Category/location filtering, text search, and paginated browsing.
- Register and edit components; all new stock starts at zero.
- Add or withdraw stock using a signed integer and required reason; movement history is paginated.
- Registered component records have no delete action to preserve their history.
- Specifications and verified-source notes, low-stock thresholds and a filter for records at/below their enabled threshold.
- Slash-separated storage paths appear as a nested hierarchy (e.g. `Lab/Shelf A/Drawer 2`); selecting a recorded location filters that exact path. Empty locations are not separately managed.
- Each component has a stable, locally generated QR identifier and printable label. Paste the decoded identifier into search, or scan using a keyboard-mode reader.
- Attach one PDF per component (up to 10 MiB), with replacement and download. The upload is checked for PDF markers, not scanned for malware; only attach trusted files.
- CSV import first previews records and initial units; confirmation performs a single atomic transaction. A successful import posts initial stock ledger entries.
- Download a consistent SQLite snapshot containing inventory, identifiers, PDF attachments and stock history.
- Data stays in SQLite. See [Catalog and recovery guide](docs/CATALOG.md) before upgrading.

## Workflow
1. POST /api/v1/components with name, category, optional manufacturer, part_number, location, notes. All new stock starts at zero.
2. POST /api/v1/components/{id}/adjustments with delta and reason. Negative stock is rejected.
3. GET /api/v1/components?q=esp32 or filter by category.
4. GET /api/v1/components/{id}/adjustments for audit history.
5. PATCH /api/v1/components/{id} to edit descriptive fields; stock can only change through adjustments.
6. GET /health for service status.
7. GET /api/v1/summary for database-wide inventory totals, categories, locations and low stock.
8. GET /api/v1/catalog.csv and /api/v1/catalog-template.csv; POST /api/v1/catalog/import?preview=true with raw UTF-8 CSV bytes, then preview=false to commit.
9. PUT /api/v1/components/{id}/datasheet?name=example.pdf with application/pdf bytes; GET to download, DELETE to remove.
10. GET /api/v1/backup for a full consistent snapshot.

The SQLite database defaults to data/lab.sqlite3; override via LAB_DB_PATH. Use the dashboard backup download or stop the service before copying the database and associated files. Do not commit inventory records, images, secrets or personal storage locations to GitHub.

## Security boundary
Development-only single-user service, no authentication. Bind to loopback only; do not expose via LAN, reverse proxy, public server or JARVIS remote calls until authentication and deployment hardening are implemented. The dashboard is not an authenticated production service. The API accepts only localhost and 127.0.0.1 host names; cross-site browser writes are also rejected. These protections are defense-in-depth, not authentication. Backups and PDFs are not encrypted; keep them private.

See docs/ROADMAP.md for milestones.
