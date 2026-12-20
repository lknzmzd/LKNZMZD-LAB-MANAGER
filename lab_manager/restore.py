"""Offline recovery to a NEW database path; never overwrites live inventory."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from .store import SCHEMA_VERSION

def restore(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_file():
        raise ValueError("Backup file does not exist")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if any(Path(str(destination) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("Destination has SQLite sidecars; choose a fresh path")
    # Reserve path atomically rather than overwriting an existing database.
    with destination.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
            if src.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Backup integrity check failed")
            if src.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                raise ValueError("Unsupported backup schema version")
            tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"components", "adjustments", "datasheets"} <= tables:
                raise ValueError("Not a Lab Manager backup")
            if src.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Backup contains invalid references")
            with closing(sqlite3.connect(destination)) as dst:
                src.backup(dst)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup")
    parser.add_argument("destination")
    args = parser.parse_args()
    print(f"Restored to {restore(args.backup, args.destination)}. Set LAB_DB_PATH to this new path before restarting.")

if __name__ == "__main__":
    main()
