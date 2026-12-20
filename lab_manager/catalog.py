"""CSV catalog exchange. Backups, not CSV, preserve IDs and movement history."""
import csv
import io
import re
from pydantic import ValidationError

TEXT_FIELDS = ("name", "category", "manufacturer", "part_number", "location", "notes", "specifications")
CSV_FIELDS = (*TEXT_FIELDS, "low_stock_threshold", "initial_quantity")
MAX_ROWS = 1000
MAX_CSV_BYTES = 5 * 1024 * 1024

class CatalogError(Exception):
    pass

class ImportConflict(Exception):
    pass

def spreadsheet_safe(value):
    # Reversible escaping: double a literal apostrophe; prefix formula-like text.
    if value.startswith("'") or value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value

def decode_text(value):
    if value.startswith("''"):
        return value[1:]
    if value.startswith("'") and spreadsheet_safe(value[1:]) != value[1:]:
        return value[1:]
    return value

def read_catalog(text, component_model, max_stock):
    rows = []
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        if tuple(next(reader, [])) != CSV_FIELDS:
            raise CatalogError("CSV header must match the downloadable catalog template")
        for index, row in enumerate(reader, 2):
            if not row:
                continue
            if len(rows) >= MAX_ROWS:
                raise CatalogError(f"CSV import is limited to {MAX_ROWS} records")
            if len(row) != len(CSV_FIELDS):
                raise CatalogError(f"Record {index}: wrong number of columns")
            values = dict(zip(CSV_FIELDS, row))
            raw_qty = values.pop("initial_quantity")
            raw_threshold = values.pop("low_stock_threshold")
            if not re.fullmatch(r"[0-9]{1,10}", raw_qty) or not re.fullmatch(r"[0-9]{1,10}", raw_threshold):
                raise CatalogError(f"Record {index}: quantities and thresholds must be non-negative integers")
            qty = int(raw_qty)
            if qty > max_stock:
                raise CatalogError(f"Record {index}: initial quantity exceeds allowed range")
            data = {field: decode_text(values[field]) for field in TEXT_FIELDS}
            try:
                data = component_model.model_validate({**data, "low_stock_threshold": int(raw_threshold)}).model_dump()
            except ValidationError as exc:
                errors = ", ".join(".".join(map(str, e["loc"])) for e in exc.errors())
                raise CatalogError(f"Record {index}: invalid field(s): {errors}") from exc
            rows.append((data, qty))
    except csv.Error as exc:
        raise CatalogError("Malformed CSV") from exc
    if not rows:
        raise CatalogError("No component records in CSV")
    return rows

def write_catalog(rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_FIELDS)
    for row in rows:
        writer.writerow([*(spreadsheet_safe(row[f]) for f in TEXT_FIELDS),
                         row["low_stock_threshold"], row["quantity"]])
    return out.getvalue()
