# LKNZMZD Lab Manager
Version 0.2.0 — Laboratory Dashboard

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
- Data stays in the existing SQLite database. No migrations are required for v0.2.0.

## Workflow
1. POST /api/v1/components with name, category, optional manufacturer, part_number, location, notes. All new stock starts at zero.
2. POST /api/v1/components/{id}/adjustments with delta and reason. Negative stock is rejected.
3. GET /api/v1/components?q=esp32 or filter by category.
4. GET /api/v1/components/{id}/adjustments for audit history.
5. PATCH /api/v1/components/{id} to edit descriptive fields; stock can only change through adjustments.
6. GET /health for service status.
7. GET /api/v1/summary for database-wide inventory totals, categories and locations.

The SQLite database defaults to data/lab.sqlite3; override via LAB_DB_PATH. Use SQLite's backup API (or stop the service before copying the database and associated files). Do not commit inventory records, images, secrets or personal storage locations to GitHub.

## Security boundary
Development-only single-user service, no authentication. Bind to loopback only; do not expose via LAN, reverse proxy, public server or JARVIS remote calls until authentication and deployment hardening are implemented. The dashboard is not an authenticated production service. The API accepts only localhost and 127.0.0.1 host names; this is defense-in-depth, not authentication.

See docs/ROADMAP.md for milestones.
