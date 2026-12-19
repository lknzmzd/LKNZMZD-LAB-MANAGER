"""Local-only HTTP API. No authentication is implemented in v0.2."""
import os
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Annotated
from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, ConfigDict, StringConstraints, Field, model_validator

from . import __version__
from .store import Store, NotFound, InvalidStock, MAX_STOCK

RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]

class ComponentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: RequiredText
    category: RequiredText
    manufacturer: ShortText = ""
    part_number: ShortText = ""
    location: ShortText = ""
    notes: Notes = ""

class ComponentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: RequiredText | None = None
    category: RequiredText | None = None
    manufacturer: ShortText | None = None
    part_number: ShortText | None = None
    location: ShortText | None = None
    notes: Notes | None = None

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

    @app.exception_handler(NotFound)
    async def missing(request: Request, exc: NotFound):
        return JSONResponse(status_code=404, content={"detail": "Component not found"})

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

    prefix = "/api/v1/components"

    @app.post(prefix, response_model=Component, status_code=201)
    def create(data: ComponentCreate):
        return store.create(data.model_dump())

    @app.get(prefix, response_model=list[Component])
    def search(q: str = Query("", max_length=120), category: str = Query("", max_length=120),
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
               location: str = Query("", max_length=120)):
        return store.list(q.strip(), category.strip(), limit, offset, location.strip())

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

    dist = Path(frontend_dir) if frontend_dir is not None else Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")
    else:
        @app.get("/", include_in_schema=False)
        def docs_redirect():
            return RedirectResponse("/docs")

    return app

app = create_app()
