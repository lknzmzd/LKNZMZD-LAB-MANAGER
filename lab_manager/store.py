"""Persistent inventory with atomic stock movements."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from .catalog import ImportConflict

MAX_STOCK = 1_000_000_000
SCHEMA_VERSION = 3
COMPONENT_FIELDS = ("name", "category", "manufacturer", "part_number", "location", "notes", "specifications", "low_stock_threshold")

class NotFound(Exception):
    pass

class InvalidStock(Exception):
    pass

class Store:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            if conn.execute("PRAGMA user_version").fetchone()[0] > SCHEMA_VERSION:
                raise RuntimeError("Database is newer than this application")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS components (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    manufacturer TEXT NOT NULL DEFAULT '',
                    part_number TEXT NOT NULL DEFAULT '',
                    location TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    quantity INTEGER NOT NULL DEFAULT 0
                        CHECK(quantity BETWEEN 0 AND 1000000000),
                    created_at TEXT NOT NULL DEFAULT
                        (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                    updated_at TEXT NOT NULL DEFAULT
                        (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                );
                CREATE TABLE IF NOT EXISTS adjustments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    component_id TEXT NOT NULL REFERENCES components(id),
                    delta INTEGER NOT NULL CHECK(delta != 0),
                    reason TEXT NOT NULL,
                    resulting_quantity INTEGER NOT NULL CHECK(resulting_quantity >= 0),
                    created_at TEXT NOT NULL DEFAULT
                        (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                );
                CREATE INDEX IF NOT EXISTS idx_adjustments_component
                    ON adjustments(component_id, id);
            """)
            # Upgrade v0.1/v0.2 databases in place; keep component IDs and ledger.
            conn.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(components)")}
            for name, definition in (
                ("specifications", "TEXT NOT NULL DEFAULT ''"),
                ("low_stock_threshold", "INTEGER NOT NULL DEFAULT 0 CHECK(low_stock_threshold BETWEEN 0 AND 1000000000)"),
                ("datasheet_name", "TEXT NOT NULL DEFAULT ''"),
            ):
                if name not in columns:
                    conn.execute(f"ALTER TABLE components ADD COLUMN {name} {definition}")
            conn.execute("""CREATE TABLE IF NOT EXISTS datasheets (
                component_id TEXT PRIMARY KEY REFERENCES components(id),
                content BLOB NOT NULL CHECK(length(content) BETWEEN 1 AND 10485760)
            )""")
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _get(conn, component_id):
        row = conn.execute("SELECT * FROM components WHERE id = ?", (component_id,)).fetchone()
        if row is None:
            raise NotFound(component_id)
        return dict(row)

    def get(self, component_id):
        with self.connection() as conn:
            return self._get(conn, component_id)

    @staticmethod
    def _insert(conn, data):
        component_id = str(uuid4())
        conn.execute(
            """INSERT INTO components
            (id,name,category,manufacturer,part_number,location,notes,specifications,low_stock_threshold)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (component_id, *(data[k] for k in COMPONENT_FIELDS)),
        )
        return component_id

    def create(self, data):
        with self.connection() as conn:
            component_id = self._insert(conn, data)
            return self._get(conn, component_id)

    @staticmethod
    def _identity(record):
        return tuple(record[k].strip().casefold() for k in
                     ("name", "category", "manufacturer", "part_number", "location"))

    def import_catalog(self, rows, preview=False):
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = {self._identity(row) for row in conn.execute(
                "SELECT name, category, manufacturer, part_number, location FROM components")}
            total_units = 0
            for index, (data, quantity) in enumerate(rows, 1):
                key = self._identity(data)
                if key in existing:
                    raise ImportConflict(f"Import record {index} duplicates an existing or earlier record; nothing imported")
                existing.add(key)
                total_units += quantity
                if not preview:
                    component_id = self._insert(conn, data)
                    if quantity:
                        self._adjust(conn, component_id, quantity, "CSV initial count")
            return {"records": len(rows), "total_units": total_units, "preview": preview}

    def export_catalog(self):
        with self.connection() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM components ORDER BY name COLLATE NOCASE, id")]

    def put_datasheet(self, component_id, name, content):
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._get(conn, component_id)
            conn.execute("INSERT INTO datasheets(component_id,content) VALUES (?,?) "
                         "ON CONFLICT(component_id) DO UPDATE SET content=excluded.content",
                         (component_id, content))
            conn.execute("UPDATE components SET datasheet_name=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                         (name, component_id))
            return self._get(conn, component_id)

    def get_datasheet(self, component_id):
        with self.connection() as conn:
            self._get(conn, component_id)
            row = conn.execute("SELECT content FROM datasheets WHERE component_id=?", (component_id,)).fetchone()
            if row is None:
                raise NotFound(component_id)
            return row["content"]

    def delete_datasheet(self, component_id):
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._get(conn, component_id)
            conn.execute("DELETE FROM datasheets WHERE component_id=?", (component_id,))
            conn.execute("UPDATE components SET datasheet_name='', updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                         (component_id,))
            return self._get(conn, component_id)

    def snapshot(self, destination):
        with self.connection() as source:
            target = sqlite3.connect(destination)
            try:
                source.backup(target)
            finally:
                target.close()

    def list(self, q="", category="", limit=50, offset=0, location="", low_stock=False):
        with self.connection() as conn:
            return [dict(row) for row in conn.execute(
                """SELECT * FROM components
                WHERE ((? = 1 AND lower(id) = lower(?)) OR (? = 0 AND
                    (? = '' OR lower(id) = lower(?) OR instr(lower(name || ' ' || manufacturer || ' ' ||
                    part_number || ' ' || location || ' ' || specifications), lower(?)) > 0)))
                AND (? = '' OR lower(category) = lower(?))
                AND (? = '' OR lower(location) = lower(?))
                AND (? = 0 OR (low_stock_threshold > 0 AND quantity <= low_stock_threshold))
                ORDER BY name COLLATE NOCASE, id LIMIT ? OFFSET ?""",
                (q.startswith("LKNZMZD-LAB:"), q.removeprefix("LKNZMZD-LAB:"), q.startswith("LKNZMZD-LAB:"), q, q, q, category, category, location, location, low_stock, limit, offset))]

    def summary(self):
        with self.connection() as conn:
            conn.execute("BEGIN")
            totals = dict(conn.execute("""
                SELECT COUNT(*) AS component_count,
                    COALESCE(SUM(quantity), 0) AS total_units,
                    COALESCE(SUM(CASE WHEN quantity = 0 THEN 1 ELSE 0 END), 0) AS out_of_stock,
                    COALESCE(SUM(CASE WHEN low_stock_threshold > 0 AND quantity <= low_stock_threshold THEN 1 ELSE 0 END), 0) AS low_stock
                FROM components
            """).fetchone())
            totals["categories"] = [dict(row) for row in conn.execute("""
                SELECT MIN(category) AS name, COUNT(*) AS component_count,
                    SUM(quantity) AS total_units
                FROM components GROUP BY lower(category) ORDER BY lower(category)
            """)]
            totals["locations"] = [dict(row) for row in conn.execute("""
                SELECT MIN(location) AS name, COUNT(*) AS component_count,
                    SUM(quantity) AS total_units
                FROM components GROUP BY lower(location) ORDER BY lower(location)
            """)]
            return totals

    def patch(self, component_id, data):
        allowed = set(COMPONENT_FIELDS)
        if not data.keys() <= allowed:
            raise ValueError("Invalid field")
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._get(conn, component_id)
            if data:
                setters = ",".join(f"{key} = ?" for key in data)
                conn.execute(
                    f"UPDATE components SET {setters}, "
                    "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?",
                    (*data.values(), component_id),
                )
            return self._get(conn, component_id)

    def adjust(self, component_id, delta, reason):
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            return self._adjust(conn, component_id, delta, reason)

    def _adjust(self, conn, component_id, delta, reason):
        component = self._get(conn, component_id)
        quantity = component["quantity"] + delta
        if not 0 <= quantity <= MAX_STOCK:
            raise InvalidStock()
        conn.execute(
            """UPDATE components SET quantity = ?,
            updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?""",
            (quantity, component_id),
        )
        cursor = conn.execute(
            """INSERT INTO adjustments (component_id,delta,reason,resulting_quantity)
            VALUES (?,?,?,?)""", (component_id, delta, reason, quantity),
        )
        return dict(conn.execute("SELECT * FROM adjustments WHERE id = ?",
                                 (cursor.lastrowid,)).fetchone())

    def history(self, component_id, limit=50, offset=0):
        with self.connection() as conn:
            self._get(conn, component_id)
            return [dict(row) for row in conn.execute(
                """SELECT * FROM adjustments WHERE component_id = ?
                ORDER BY id DESC LIMIT ? OFFSET ?""", (component_id, limit, offset))]
