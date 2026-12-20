"""Local-only HTTP API. No authentication is implemented in v0.3."""
import os
import tempfile
from urllib.parse import urlsplit
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Annotated
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.background import BackgroundTask
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, ConfigDict, StringConstraints, Field, model_validator

from . import __version__
from .store import Store, NotFound, InvalidStock, MAX_STOCK
from .catalog import CatalogError, ImportConflict, MAX_CSV_BYTES, read_catalog, write_catalog

RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Specifications = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
Threshold = Annotated[int, Field(strict=True, ge=0, le=MAX_STOCK)]
MAX_PDF_BYTES = 10 * 1024 * 1024

async def read_bounded(request, maximum):
    length = request.headers.get("content-length")
    if length is not None:
        try:
            if int(length) > maximum:
                raise HTTPException(413, "File exceeds upload limit")
        except ValueError:
            raise HTTPException(400, "Invalid content length")
    parts = bytearray()
    async for chunk in request.stream():
        if len(parts) + len(chunk) > maximum:
            raise HTTPException(413, "File exceeds upload limit")
        parts.extend(chunk)
    return bytes(parts)


class ComponentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: RequiredText
    category: RequiredText
    manufacturer: ShortText = ""
    part_number: ShortText = ""
    location: ShortText = ""
    notes: Notes = ""
    specifications: Specifications = ""
    low_stock_threshold: Threshold = 0

class ComponentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: RequiredText | None = None
    category: RequiredText | None = None
    manufacturer: ShortText | None = None
    part_number: ShortText | None = None
    location: ShortText | None = None
    notes: Notes | None = None
    specifications: Specifications | None = None
    low_stock_threshold: Threshold | None = None

    @model_validator(mode="after")
    def reject_nulls(self):
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Use an empty string to clear optional text; null is not supported")
        return self

class Adjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delta: Annotated[int, Field(strict=True, ge=-MAX_STOCK, le=MAX_STOCK)]
    reason: RequiredText

    @model_validator(mode="after")
    def nonzero(self):
        if self.delta == 0:
            raise ValueError("Delta cannot be zero")
        return self

class Component(ComponentCreate):
    id: str
    quantity: int
    datasheet_name: str
    created_at: str
    updated_at: str

class AdjustmentRecord(Adjustment):
    id: int
    component_id: str
    resulting_quantity: int
    created_at: str

class InventoryGroup(BaseModel):
    name: str
    component_count: int
    total_units: int

class InventorySummary(BaseModel):
    component_count: int
    total_units: int
    out_of_stock: int
    low_stock: int
    categories: list[InventoryGroup]
    locations: list[InventoryGroup]

def create_app(db_path=None, frontend_dir=None):
    store = Store(db_path or os.environ.get("LAB_DB_PATH", "data/lab.sqlite3"))

    @asynccontextmanager
    async def lifespan(app):
        store.initialize()
        yield

    app = FastAPI(title="LKNZMZD Lab Manager", version=__version__, lifespan=lifespan)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def local_write_guard(request: Request, call_next):
        # Deny cross-site browser writes, including simple CSV/PDF POSTs.
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin:
                try:
                    parsed = urlsplit(origin)
                    # Vite local development proxy is explicitly supported.
                    allowed = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"} and (
                        parsed.netloc == request.headers.get("host") or parsed.port == 5173)
                except ValueError:
                    allowed = False
                if not allowed:
                    return JSONResponse(status_code=403, content={"detail": "Cross-origin writes are not allowed"})
            if request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse(status_code=403, content={"detail": "Cross-site writes are not allowed"})
        return await call_next(request)

    @app.exception_handler(CatalogError)
    async def invalid_catalog(request: Request, exc: CatalogError):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(ImportConflict)
    async def import_conflict(request: Request, exc: ImportConflict):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(NotFound)
    async def missing(request: Request, exc: NotFound):
        return JSONResponse(status_code=404, content={"detail": "Component or datasheet not found"})

    @app.exception_handler(InvalidStock)
    async def bad_stock(request: Request, exc: InvalidStock):
        return JSONResponse(status_code=409, content={"detail": "Stock adjustment exceeds allowed range"})

    @app.get("/health")
    def health():
        with store.connection() as conn:
            conn.execute("SELECT 1 FROM components LIMIT 1").fetchone()
        return {"status": "ok", "version": __version__}

    @app.get("/api/v1/summary", response_model=InventorySummary)
    def summary():
        return store.summary()

    @app.get("/api/v1/catalog.csv")
    def export_catalog():
        return Response(write_catalog(store.export_catalog()), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="lab-catalog.csv"'})

    @app.get("/api/v1/catalog-template.csv")
    def template():
        return Response(write_catalog([]), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="lab-template.csv"'})

    @app.post("/api/v1/catalog/import")
    async def import_catalog(request: Request, preview: bool = True):
        raw = await read_bounded(request, MAX_CSV_BYTES)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise CatalogError("CSV must be UTF-8 encoded") from exc
        rows = read_catalog(text, ComponentCreate, MAX_STOCK)
        # Run blocking SQLite work away from the event loop.
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(store.import_catalog, rows, preview)

    @app.get("/api/v1/backup")
    def backup():
        with tempfile.NamedTemporaryFile(prefix="lab-backup-", suffix=".sqlite3", delete=False) as handle:
            path = Path(handle.name)
        try:
            store.snapshot(path)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return FileResponse(path, filename="lab-backup.sqlite3", media_type="application/octet-stream",
                            background=BackgroundTask(path.unlink, missing_ok=True),
                            headers={"Cache-Control": "no-store"})

    prefix = "/api/v1/components"

    @app.post(prefix, response_model=Component, status_code=201)
    def create(data: ComponentCreate):
        return store.create(data.model_dump())

    @app.get(prefix, response_model=list[Component])
    def search(q: str = Query("", max_length=120), category: str = Query("", max_length=120),
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
               location: str = Query("", max_length=120), low_stock: bool = False):
        return store.list(q.strip(), category.strip(), limit, offset, location.strip(), low_stock)

    @app.get(prefix + "/{component_id}", response_model=Component)
    def get(component_id: str):
        return store.get(component_id)

    @app.patch(prefix + "/{component_id}", response_model=Component)
    def patch(component_id: str, data: ComponentPatch):
        return store.patch(component_id, data.model_dump(exclude_unset=True))

    @app.post(prefix + "/{component_id}/adjustments", response_model=AdjustmentRecord, status_code=201)
    def adjust(component_id: str, data: Adjustment):
        return store.adjust(component_id, data.delta, data.reason)

    @app.get(prefix + "/{component_id}/adjustments", response_model=list[AdjustmentRecord])
    def history(component_id: str, limit: int = Query(50, ge=1, le=200),
                offset: int = Query(0, ge=0)):
        return store.history(component_id, limit, offset)

    @app.put(prefix + "/{component_id}/datasheet", response_model=Component)
    async def put_datasheet(component_id: str, request: Request,
                            name: str = Query(..., min_length=1, max_length=120)):
        if not name.lower().endswith(".pdf") or any(c in name for c in "/\\") or any(ord(c) < 32 for c in name):
            raise HTTPException(422, "Use a simple PDF filename")
        if request.headers.get("content-type", "").split(";")[0].lower() != "application/pdf":
            raise HTTPException(415, "Only application/pdf is accepted")
        content = await read_bounded(request, MAX_PDF_BYTES)
        if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-2048:]:
            raise HTTPException(422, "File does not look like a PDF")
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(store.put_datasheet, component_id, name, content)

    @app.get(prefix + "/{component_id}/datasheet")
    def get_datasheet(component_id: str):
        return Response(store.get_datasheet(component_id), media_type="application/octet-stream",
                        headers={"Content-Disposition": 'attachment; filename="datasheet.pdf"',
                                 "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})

    @app.delete(prefix + "/{component_id}/datasheet", response_model=Component)
    def delete_datasheet(component_id: str):
        return store.delete_datasheet(component_id)

    dist = Path(frontend_dir) if frontend_dir is not None else Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")
    else:
        @app.get("/", include_in_schema=False)
        def docs_redirect():
            return RedirectResponse("/docs")

    return app

app = create_app()
