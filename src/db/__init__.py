"""
=============================================================================
src/db - Modular SQLite & FTS5 Persistence Package
=============================================================================
"""

import os
import json
from typing import Optional

from src.db.connection import DatabaseBase
from src.db.jobs_repo import JobsRepositoryMixin
from src.db.candidates_repo import CandidatesRepositoryMixin


class JobsDatabase(JobsRepositoryMixin, CandidatesRepositoryMixin, DatabaseBase):
    """Unified SQLite + FTS5 repository composing jobs, candidates, reports, and cache layers."""


def get_db(db_path: Optional[str] = None) -> JobsDatabase:
    """Returns a configured JobsDatabase instance."""
    return JobsDatabase(db_path)


def migrate_json_to_db(json_path: str, db_path: Optional[str] = None, partition_data: bool = True) -> JobsDatabase:
    """Migrates a raw jobs JSON dataset into SQLite and optionally partitions metadata."""
    if not os.path.exists(json_path):
        print(f"❌ JSON file not found: {json_path}")
        return None

    print(f"📂 Loading JSON data from: {json_path}")
    with open(json_path, "r", encoding="utf-8") as f:
        jobs = json.load(f)
    print(f"  ├ Loaded {len(jobs)} job records")

    if partition_data:
        print("  ├ Computing country/remote partition metadata...")
        from scripts.partition_jobs import detect_country_and_mode
        for job in jobs:
            if not job.get("normalized_country"):
                cntry, is_rem, mode = detect_country_and_mode(job)
                job["normalized_country"] = cntry
                job["is_remote"] = is_rem
                job["work_mode"] = mode

    db = JobsDatabase(db_path)
    print(f"  ├ Database file: {db.db_path}")
    print(f"  ├ Importing {len(jobs)} jobs into SQLite...")

    db.bulk_import_jobs(jobs)
    stats = db.get_stats()
    print(f"\n{'=' * 70}")
    print("📊 MIGRATION COMPLETE!")
    print(f"  ├ Total Jobs in DB: {stats['total_jobs']}")
    print(f"  ├ Remote Jobs: {stats['total_remote']}")
    print(f"  ├ Unique Skills: {stats['unique_skills']}")
    print(f"  ├ Unique Companies: {stats['unique_companies']}")
    print(f"  ├ DB File Size: {stats['db_size_mb']} MB")
    print(f"{'=' * 70}\n")

    return db


__all__ = ["JobsDatabase", "get_db", "migrate_json_to_db"]
