# LKNZMZD Lab Manager
Version 0.1.0 — Laboratory Foundation

Local-first inventory service for electronics and robotics. The inventory is the source of truth; JARVIS will consume a future authenticated API. No AI identification, hardware control or electrical compatibility claims are included.

## Quick start (Windows PowerShell, Python 3.12)
```powershell
git clone https://github.com/lknzmzd/LKNZMZD-LAB-MANAGER.git
cd LKNZMZD-LAB-MANAGER
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn lab_manager.api:app --host 127.0.0.1 --port 8000
```
Open http://127.0.0.1:8000/docs for the interactive API. Use a different port if occupied.
Linux: use python3.12 -m venv .venv and .venv/bin/python instead.
Run tests: `python -m pytest -q` in the activated environment.

## Workflow
1. POST /api/v1/components with name, category, optional manufacturer, part_number, location, notes. All new stock starts at zero.
2. POST /api/v1/components/{id}/adjustments with delta and reason. Negative stock is rejected.
3. GET /api/v1/components?q=esp32 or filter by category.
4. GET /api/v1/components/{id}/adjustments for audit history.
5. PATCH /api/v1/components/{id} to edit descriptive fields; stock can only change through adjustments.
6. GET /health for service status.

The SQLite database defaults to data/lab.sqlite3; override via LAB_DB_PATH. Use SQLite's backup API (or stop the service before copying the database and associated files). Do not commit inventory records, images, secrets or personal storage locations to GitHub.

## Security boundary
Development-only single-user service, no authentication. Bind to loopback only; do not expose via LAN, reverse proxy, public server or JARVIS remote calls until authentication and deployment hardening are implemented. The interactive docs are the temporary interface, not the production dashboard.

See docs/ROADMAP.md for milestones.
