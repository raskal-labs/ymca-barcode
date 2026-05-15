#!/usr/bin/env python3
"""
db_manager.py
Handles the local "database" (JSON and JSONL files) for YMCA Card Maker.
Can be executed directly via CLI for remote SSH ingest.
"""

import json
from pathlib import Path

class DatabaseManager:
    def __init__(self, db_dir: str = ".databases"):
        # Resolve path relative to project root if a relative string is passed
        self.db_dir = Path(db_dir)
        self.db_dir.mkdir(exist_ok=True)

        self.barcodes_db = self.db_dir / "barcodes.jsonl"
        self.jobs_db = self.db_dir / "jobs.json"
        self.custom_assocs_db = self.db_dir / "custom_associations.json"

        # Ensure files exist
        if not self.barcodes_db.exists(): self.barcodes_db.touch()
        if not self.jobs_db.exists(): self.jobs_db.write_text("{}")
        if not self.custom_assocs_db.exists(): self.custom_assocs_db.write_text("[]")

    # --- BARCODES (JSONL) ---
    def save_barcode(self, barcode: str, association: str = "", notes: str = "") -> None:
        record = {"barcode": barcode, "association": association, "notes": notes}
        with open(self.barcodes_db, 'a', encoding='utf-8') as f:
            f.write(json.dumps(record) + "\n")

    def get_all_barcodes(self) -> list[dict]:
        records = []
        if not self.barcodes_db.exists(): return []
        with open(self.barcodes_db, 'r', encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    records.append(json.loads(line))
        return records

    def find_by_query(self, query: str) -> list[dict]:
        """Search barcodes and notes for a matching string (case-insensitive)."""
        query = query.lower()
        results = []
        for rec in self.get_all_barcodes():
            if query in rec['barcode'].lower() or query in rec['notes'].lower():
                results.append(rec)
        return results

    # --- JOBS (JSON Dict) ---
    def save_job(self, job_name: str, positions: dict) -> None:
        jobs = self.get_all_jobs()
        jobs[job_name] = {"positions": positions}
        self.jobs_db.write_text(json.dumps(jobs, indent=2), encoding='utf-8')

    def get_all_jobs(self) -> dict:
        return json.loads(self.jobs_db.read_text(encoding='utf-8'))

    # --- CUSTOM ASSOCIATIONS ---
    def get_custom_associations(self) -> list[dict]:
        return json.loads(self.custom_assocs_db.read_text(encoding='utf-8'))

    def save_custom_association(self, name: str, url: str, title: str) -> None:
        assocs = self.get_custom_associations()
        assocs = [a for a in assocs if a['name'] != name]
        assocs.append({"name": name, "url": url, "title": title})
        self.custom_assocs_db.write_text(json.dumps(assocs, indent=2), encoding='utf-8')

    def delete_custom_association(self, name: str) -> None:
        assocs = [a for a in self.get_custom_associations() if a['name'] != name]
        self.custom_assocs_db.write_text(json.dumps(assocs, indent=2), encoding='utf-8')


# ==========================================
# CLI HOOK FOR SSH / AUTOMATION INGESTION
# ==========================================
if __name__ == "__main__":
    import argparse
    import sys

    # Resolve paths relative to where the script lives 
    app_root = Path(__file__).resolve().parent.parent
    default_db_dir = app_root / ".databases"

    p = argparse.ArgumentParser(description="Direct DB manipulation for YMCA Card Maker.")
    p.add_argument("--add-barcode", help="Barcode data to save directly to JSONL")
    p.add_argument("--assoc", default="", help="Association name (optional)")
    p.add_argument("--notes", default="Added via CLI hook", help="Optional notes")
    p.add_argument("--db-dir", default=str(default_db_dir), help="Path to database directory")

    args = p.parse_args()

    if args.add_barcode:
        db = DatabaseManager(args.db_dir)
        db.save_barcode(args.add_barcode, args.assoc, args.notes)
        print(f"SUCCESS: Logged '{args.add_barcode}' to {args.db_dir}/barcodes.jsonl")
        sys.exit(0)
    else:
        p.print_help()
        sys.exit(1)
