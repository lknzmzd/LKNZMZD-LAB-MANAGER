"""Optional Chromium end-to-end test against a real temporary ASGI/SQLite app.

Build frontend first. Install playwright and its Chromium (or set LAB_CHROMIUM_PATH).
Run from the repository root: python -m scripts.browser_smoke
"""
import csv
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect
from lab_manager.api import create_app
from lab_manager.catalog import CSV_FIELDS

def main():
    with TemporaryDirectory() as d, TestClient(create_app(Path(d)/"db.sqlite3"), base_url="http://localhost") as client, sync_playwright() as p:
        options = {}
        if os.environ.get("LAB_CHROMIUM_PATH"):
            options["executable_path"] = os.environ["LAB_CHROMIUM_PATH"]
            options["args"] = ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--single-process"]
        browser = p.chromium.launch(**options)
        try:
            page = browser.new_page(viewport={"width":1440,"height":1000})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            # Route browser requests into the actual application, avoiding port collisions.
            def serve(route):
                req = route.request
                response = client.request(req.method, req.url, content=req.post_data_buffer,
                                          headers={"content-type":req.headers.get("content-type","application/json")},
                                          follow_redirects=False)
                route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)
            page.route("http://localhost/**", serve)
            page.goto("http://localhost/")
            expect(page.get_by_text("Local API connected")).to_be_visible(timeout=10000)
            page.get_by_role("button", name="Register component").click()
            page.get_by_label("Component name").fill("ESP32-CAM")
            page.get_by_label("Category", exact=False).fill("Boards")
            page.get_by_label("Storage location", exact=False).fill("Lab/Shelf A/Drawer 2")
            page.get_by_label("Low-stock threshold").fill("5")
            page.get_by_label("Specifications").fill("3.3 V; source: example datasheet")
            page.get_by_role("button", name="Create record").click()
            expect(page.get_by_text("Component registered.", exact=False)).to_be_visible()
            expect(page.get_by_alt_text("QR code for ESP32-CAM")).to_be_visible()
            page.get_by_label("Attach PDF").set_input_files({
                "name":"test.pdf","mimeType":"application/pdf","buffer":b"%PDF-1.4\nexample fixture\n%%EOF\n"
            })
            expect(page.get_by_text("Datasheet attached.")).to_be_visible()
            expect(page.get_by_role("link",name="test.pdf")).to_be_visible()
            page.get_by_label("Quantity change").fill("+3")
            page.get_by_label("Reason",exact=True).fill("Initial inventory")
            page.get_by_role("button",name="Record movement").click()
            expect(page.locator(".balance strong")).to_have_text("3")
            expect(page.get_by_role("cell",name="Initial inventory")).to_be_visible()
            code = page.locator("#print-label small").inner_text()
            page.emulate_media(media="print")
            page.evaluate("""() => { window.print = () => {
                window.labelPrintOk = document.body.classList.contains('printing-label')
                    && getComputedStyle(document.querySelector('.top')).display === 'none'
                    && getComputedStyle(document.getElementById('print-label')).display !== 'none';
            }; }""")
            page.get_by_role("button", name="Print label").click()
            assert page.evaluate("window.labelPrintOk") is True
            page.emulate_media(media="screen")
            page.get_by_role("button",name="Close ×").click()
            page.get_by_role("button",name="Drawer 2").click()
            expect(page.get_by_role("button",name="ESP32-CAM",exact=True)).to_be_visible()
            page.get_by_role("button",name="Clear filters").click()
            page.get_by_label("Search inventory").fill(code)
            expect(page.get_by_role("button",name="ESP32-CAM",exact=True)).to_be_visible()
            page.get_by_role("button",name="Clear filters").click()
            out = io.StringIO()
            writer = csv.DictWriter(out,fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerow(dict(name="SG90",category="Servo",manufacturer="",part_number="",location="Lab/Shelf B",
                                 notes="",specifications="",low_stock_threshold="0",initial_quantity="8"))
            page.get_by_label("Import UTF-8 CSV").set_input_files({
                "name":"catalog.csv","mimeType":"text/csv","buffer":out.getvalue().encode()
            })
            page.get_by_role("button",name="Preview import").click()
            expect(page.get_by_text("1 new record · 8 initial units")).to_be_visible()
            page.get_by_role("button",name="Confirm import").click()
            expect(page.get_by_text("Imported 1 record and 8 units.")).to_be_visible()
            expect(page.get_by_role("button",name="SG90",exact=True)).to_be_visible()
            page.get_by_role("button",name="Low stock only").click()
            expect(page.get_by_role("button",name="ESP32-CAM",exact=True)).to_be_visible()
            expect(page.get_by_role("button",name="SG90",exact=True)).to_have_count(0)
            page.get_by_role("button",name="Clear filters").click()
            page.get_by_role("button",name="ESP32-CAM",exact=True).click()
            expect(page.get_by_role("link",name="test.pdf")).to_be_visible()
            if os.environ.get("LAB_SMOKE_SCREENSHOTS"):
                directory = Path(os.environ["LAB_SMOKE_SCREENSHOTS"])
                directory.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(directory/"desktop.png"),full_page=True)
            page.set_viewport_size({"width":390,"height":844})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            if os.environ.get("LAB_SMOKE_SCREENSHOTS"):
                page.screenshot(path=str(directory/"mobile.png"),full_page=True)
            page.reload()
            expect(page.get_by_role("button",name="SG90",exact=True)).to_be_visible()
            assert not errors, errors
            print("Browser smoke passed: registration, threshold, PDF, QR, print isolation, nested location, CSV import, filters, persistence, mobile width and no JS exceptions.")
        finally:
            browser.close()

if __name__ == "__main__":
    main()
