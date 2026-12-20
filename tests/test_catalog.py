"""v0.3 integration tests; runnable with unittest or pytest."""
import csv
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from lab_manager.api import create_app, MAX_PDF_BYTES
from lab_manager.catalog import CSV_FIELDS, spreadsheet_safe, decode_text
from lab_manager.restore import restore
from lab_manager.store import SCHEMA_VERSION

BASE = "/api/v1/components"
PDF = b"%PDF-1.4\nexample fixture\n%%EOF\n"

def csv_bytes(*records):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=CSV_FIELDS)
    writer.writeheader()
    for record in records:
        values = {k: "" for k in CSV_FIELDS}
        values.update(name="Board", category="Electronics", low_stock_threshold="0", initial_quantity="0")
        values.update(record)
        writer.writerow(values)
    return out.getvalue().encode()

class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "current.sqlite3"
        self.client = TestClient(create_app(self.db), base_url="http://localhost")
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def create(self, **fields):
        response = self.client.post(BASE, json={"name":"ESP32", "category":"Board", **fields})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def import_csv(self, data, preview=True):
        return self.client.post("/api/v1/catalog/import", params={"preview": str(preview).lower()},
                                content=data, headers={"Content-Type":"text/csv"})

    def test_threshold_search_and_qr(self):
        c = self.create(low_stock_threshold=5, specifications="3.3V; reference rev B",
                        location="Lab/Shelf A/Drawer 2")
        d = self.create(name="Other", specifications="LKNZMZD-LAB:"+c["id"])
        self.assertEqual(self.client.get("/api/v1/summary").json()["low_stock"],1)
        self.assertEqual(self.client.get(BASE,params={"q":"3.3v"}).json()[0]["id"],c["id"])
        self.assertEqual([x["id"] for x in self.client.get(BASE,params={"q":"LKNZMZD-LAB:"+c["id"]}).json()],[c["id"]])
        self.assertEqual([x["id"] for x in self.client.get(BASE,params={"low_stock":"true"}).json()],[c["id"]])
        self.assertEqual(self.client.post(BASE+"/"+c["id"]+"/adjustments",json={"delta":5,"reason":"Count"}).status_code,201)
        self.assertEqual(self.client.get("/api/v1/summary").json()["low_stock"],1)
        self.client.post(BASE+"/"+c["id"]+"/adjustments",json={"delta":1,"reason":"More"})
        self.assertEqual(self.client.get("/api/v1/summary").json()["low_stock"],0)
        self.assertEqual(self.client.get(BASE,params={"location":"Lab/Shelf A/Drawer 2"}).json()[0]["id"],c["id"])
        for bad in (-1, 1.5, True, "2", None, 1000000001):
            self.assertEqual(self.client.patch(BASE+"/"+c["id"],json={"low_stock_threshold":bad}).status_code,422)

    def test_csv_preview_import_and_history(self):
        data = csv_bytes({"name":"Électron", "notes":"Two lines\nwith comma, yes", "initial_quantity":"7","low_stock_threshold":"9"},
                         {"name":"Motor", "initial_quantity":"0"})
        preview = self.import_csv(data)
        self.assertEqual(preview.json(), {"records":2,"total_units":7,"preview":True})
        self.assertEqual(self.client.get("/api/v1/summary").json()["component_count"],0)
        result = self.import_csv(data,False)
        self.assertEqual(result.status_code,200,result.text)
        record=self.client.get(BASE,params={"q":"Électron"}).json()[0]
        self.assertEqual(record["quantity"],7)
        self.assertEqual(record["low_stock_threshold"],9)
        self.assertEqual(record["notes"],"Two lines\nwith comma, yes")
        self.assertEqual(self.client.get(BASE+"/"+record["id"]+"/adjustments").json()[0]["reason"],"CSV initial count")
        self.assertEqual(self.import_csv(data,False).status_code,409)
        self.assertEqual(self.client.get("/api/v1/summary").json()["component_count"],2)

    def test_csv_atomic_duplicate_and_invalid(self):
        self.create()
        data=csv_bytes({"name":"Fresh"},{"name":"esp32","category":"board"})
        self.assertEqual(self.import_csv(data,False).status_code,409)
        self.assertEqual(self.client.get("/api/v1/summary").json()["component_count"],1)
        for data in (b"incorrect,header\nfoo,bar", b"\xff", csv_bytes({"initial_quantity":"-1"}),
                     csv_bytes({"low_stock_threshold":"1.0"}),csv_bytes({"initial_quantity":"1000000001"}),
                     csv_bytes({"name":" "}),csv_bytes()):
            self.assertEqual(self.import_csv(data,False).status_code,422)
        self.assertEqual(self.import_csv(csv_bytes({"name":"same"},{"name":"Same"}),False).status_code,409)
        self.assertEqual(self.client.get("/api/v1/summary").json()["component_count"],1)

    def test_spreadsheet_escaping_and_roundtrip(self):
        for value in ["=HYPERLINK(1)"," +2","-5","@abc","'literal","''x","a,b","normal","\tformula"]:
            self.assertEqual(decode_text(spreadsheet_safe(value)),value)
        c=self.create(notes="=SUM(1,2)", specifications="'literal")
        data=self.client.get("/api/v1/catalog.csv").content
        rows=list(csv.DictReader(io.StringIO(data.decode())))
        self.assertEqual(rows[0]["notes"],"'=SUM(1,2)")
        with TestClient(create_app(self.root/"other.db"),base_url="http://localhost") as other:
            r=other.post("/api/v1/catalog/import?preview=false",content=data)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(other.get(BASE).json()[0]["notes"],c["notes"])
            self.assertEqual(other.get(BASE).json()[0]["specifications"],c["specifications"])

    def test_pdf_lifecycle_and_rejection(self):
        c=self.create()
        link=BASE+"/"+c["id"]+"/datasheet"
        self.assertEqual(self.client.get(link).status_code,404)
        self.assertEqual(self.client.put(link,params={"name":"sheet.pdf"},content=PDF,headers={"Content-Type":"text/plain"}).status_code,415)
        for name,value in [("../a.pdf",PDF),("wrong.pdf",b"not a pdf"),("wrong.txt",PDF)]:
            self.assertEqual(self.client.put(link,params={"name":name},content=value,headers={"Content-Type":"application/pdf"}).status_code,422)
        self.assertEqual(self.client.put(link,params={"name":"large.pdf"},content=b"x"*(MAX_PDF_BYTES+1),
                                        headers={"Content-Type":"application/pdf"}).status_code,413)
        uploaded=self.client.put(link,params={"name":"board.pdf"},content=PDF,headers={"Content-Type":"application/pdf"})
        self.assertEqual(uploaded.status_code,200,uploaded.text)
        self.assertEqual(uploaded.json()["datasheet_name"],"board.pdf")
        download=self.client.get(link)
        self.assertEqual(download.content,PDF)
        self.assertIn("attachment",download.headers["content-disposition"])
        self.assertEqual(self.client.delete(link).json()["datasheet_name"],"")
        self.assertEqual(self.client.get(link).status_code,404)

    def test_backup_restore_preserves_metadata_pdf_and_ledger(self):
        c=self.create(low_stock_threshold=3)
        link=BASE+"/"+c["id"]
        self.client.post(link+"/adjustments",json={"delta":4,"reason":"Count"})
        self.client.put(link+"/datasheet",params={"name":"sheet.pdf"},content=PDF,headers={"Content-Type":"application/pdf"})
        snap=self.client.get("/api/v1/backup")
        self.assertEqual(snap.status_code,200)
        source=self.root/"backup.sqlite3"
        source.write_bytes(snap.content)
        dest=self.root/"new.sqlite3"
        self.assertEqual(restore(source,dest),dest)
        with self.assertRaises(FileExistsError):restore(source,dest)
        with TestClient(create_app(dest),base_url="http://localhost") as other:
            self.assertEqual(other.get(link).json()["quantity"],4)
            self.assertEqual(other.get(link).json()["low_stock_threshold"],3)
            self.assertEqual(other.get(link+"/datasheet").content,PDF)
            self.assertEqual(other.get(link+"/adjustments").json()[0]["delta"],4)
        bad=self.root/"invalid.sqlite3";bad.write_bytes(b"not sqlite")
        failed=self.root/"failed.sqlite3"
        with self.assertRaises(sqlite3.Error):restore(bad,failed)
        self.assertFalse(failed.exists())

    def test_cross_origin_writes_denied(self):
        for origin in ("https://attacker.example", "null", "http://localhost:9000"):
            self.assertEqual(self.client.post(BASE,json={"name":"X","category":"Y"},headers={"Origin":origin}).status_code,403)
        self.assertEqual(self.client.post(BASE,json={"name":"X","category":"Y"},headers={"Origin":"http://localhost"}).status_code,201)

    def test_upgrade_v02_preserves_ledger(self):
        old=self.root/"old.sqlite3"
        with sqlite3.connect(old) as db:
            db.executescript("""
                CREATE TABLE components(id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
                  manufacturer TEXT NOT NULL DEFAULT '', part_number TEXT NOT NULL DEFAULT '',
                  location TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', quantity INTEGER NOT NULL,
                  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE TABLE adjustments(id INTEGER PRIMARY KEY AUTOINCREMENT, component_id TEXT NOT NULL REFERENCES components(id),
                  delta INTEGER NOT NULL, reason TEXT NOT NULL, resulting_quantity INTEGER NOT NULL, created_at TEXT NOT NULL);
                INSERT INTO components VALUES('legacy','Old board','Board','','','Drawer A','Original',7,'2025-01-01','2025-01-02');
                INSERT INTO adjustments VALUES(1,'legacy',7,'Initial count',7,'2025-01-02');
            """)
        for _ in range(2):
            with TestClient(create_app(old),base_url="http://localhost") as previous:
                c=previous.get(BASE+"/legacy").json()
                self.assertEqual((c["id"],c["quantity"],c["notes"],c["created_at"]),("legacy",7,"Original","2025-01-01"))
                self.assertEqual(c["specifications"],"")
                self.assertEqual(c["low_stock_threshold"],0)
                self.assertEqual(previous.get(BASE+"/legacy/adjustments").json()[0]["id"],1)
        with sqlite3.connect(old) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],SCHEMA_VERSION)

if __name__ == "__main__":
    unittest.main()
