"""
=============================================================================
src/db/connection.py - SQLite Connection, Schema DDL, WAL Cache & Hydration
=============================================================================
"""

import os
import re
import json
import sqlite3
import hashlib
from collections import defaultdict
from typing import List, Dict, Any, Optional, Tuple
from contextlib import contextmanager

try:
    from config import DB_PATH
except ImportError:
    DB_PATH = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "data", "processed", "jobs.db"
    )


class DatabaseBase:
    """Base SQLite connection manager, schema initializer, and WAL cache sync."""

    DEFAULT_DB_PATH = DB_PATH

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or self.DEFAULT_DB_PATH
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._matching_cache: Dict[str, List[Dict[str, Any]]] = {}
        self._cache_version: int = 0
        self._last_data_version: Optional[Tuple[int, int]] = None
        self._init_db()

    def _invalidate_cache(self):
        """Invalidates in-memory matching read cache upon writes or deletes."""
        self._matching_cache.clear()
        self._cache_version += 1
        self._last_data_version = None

    def _current_db_mtime_sig(self) -> Tuple[int, int]:
        """O(1) filesystem stat signature covering both main DB file and WAL file (< 0.02ms)."""
        try:
            db_ns = os.stat(self.db_path).st_mtime_ns if os.path.exists(self.db_path) else 0
            wal_path = f"{self.db_path}-wal"
            wal_ns = os.stat(wal_path).st_mtime_ns if os.path.exists(wal_path) else 0
            return (db_ns, wal_ns)
        except Exception:
            return (0, 0)

    def _sync_cache_with_external_writes(self):
        """
        Detects external writes to jobs.db across processes via zero-SQL stat mtime check (< 0.02ms).
        Ignores clean empty WAL unlink transitions where main DB mtime did not advance.
        """
        db_ns, wal_ns = self._current_db_mtime_sig()
        if self._last_data_version is None:
            self._last_data_version = (db_ns, wal_ns)
            return
        prev_db_ns, prev_wal_ns = self._last_data_version
        if db_ns != prev_db_ns or (wal_ns > 0 and wal_ns != prev_wal_ns):
            self._matching_cache.clear()
            self._last_data_version = (db_ns, wal_ns)

    @staticmethod
    def compute_signature_hash(title: str, company: str) -> str:
        """Computes a canonical MD5 signature on normalized (Title + Company) to prevent duplicates."""
        t = re.sub(r'[^a-z0-9\u0600-\u06ff]+', ' ', (title or "").lower()).strip()
        c = re.sub(r'[^a-z0-9\u0600-\u06ff]+', ' ', (company or "").lower()).strip()
        if not t or not c:
            return ""
        return hashlib.md5(f"{t}|{c}".encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def _to_str(val: Any, default: str = "") -> str:
        """Safely normalizes any value (list, dict, int, float, None) to string."""
        if val is None:
            return default
        if isinstance(val, list):
            return ", ".join(str(x).strip() for x in val if x)
        if isinstance(val, dict):
            return json.dumps(val, ensure_ascii=False)
        return str(val).strip()

    @contextmanager
    def _get_conn(self):
        """Thread-safe connection context manager with WAL mode & foreign keys."""
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        """Creates all tables, FTS5 indexes, triggers, and schema migrations."""
        with self._get_conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id          TEXT UNIQUE NOT NULL,
                    title           TEXT NOT NULL,
                    company         TEXT NOT NULL DEFAULT '',
                    location        TEXT NOT NULL DEFAULT '',
                    country         TEXT NOT NULL DEFAULT '',
                    category        TEXT DEFAULT '',
                    experience_level TEXT DEFAULT 'Mid-Level',
                    job_type        TEXT DEFAULT 'Full-time',
                    source_url      TEXT DEFAULT '',
                    source_api      TEXT DEFAULT '',
                    cleaned_description TEXT DEFAULT '',
                    original_description TEXT DEFAULT '',
                    posted_at       TEXT DEFAULT '',
                    normalized_country TEXT DEFAULT '',
                    is_remote       INTEGER DEFAULT 0,
                    work_mode       TEXT DEFAULT 'On-site',
                    created_at      TEXT DEFAULT (datetime('now')),
                    updated_at      TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS skills (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    name            TEXT UNIQUE NOT NULL,
                    name_lower      TEXT UNIQUE NOT NULL
                );

                CREATE TABLE IF NOT EXISTS job_skills (
                    job_id          INTEGER NOT NULL,
                    skill_id        INTEGER NOT NULL,
                    PRIMARY KEY (job_id, skill_id),
                    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE,
                    FOREIGN KEY (skill_id) REFERENCES skills(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS scrape_runs (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_name     TEXT NOT NULL,
                    jobs_fetched    INTEGER DEFAULT 0,
                    jobs_new        INTEGER DEFAULT 0,
                    jobs_closed     INTEGER DEFAULT 0,
                    run_at          TEXT DEFAULT (datetime('now')),
                    duration_sec    REAL DEFAULT 0,
                    status          TEXT DEFAULT 'completed'
                );

                CREATE TABLE IF NOT EXISTS candidates (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name       TEXT NOT NULL DEFAULT '',
                    headline        TEXT DEFAULT '',
                    email           TEXT DEFAULT '',
                    phone           TEXT DEFAULT '',
                    location        TEXT DEFAULT '',
                    primary_domain  TEXT DEFAULT '',
                    seniority_level TEXT DEFAULT 'Junior',
                    total_years_experience REAL DEFAULT 0.0,
                    professional_summary TEXT DEFAULT '',
                    skills_flat     TEXT DEFAULT '',
                    profile_json    TEXT NOT NULL,
                    source_filename TEXT DEFAULT '',
                    created_at      TEXT DEFAULT (datetime('now')),
                    updated_at      TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS reports (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    candidate_name  TEXT NOT NULL DEFAULT '',
                    target_domain   TEXT DEFAULT '',
                    seniority_assessment TEXT DEFAULT '',
                    executive_arabic_summary TEXT DEFAULT '',
                    executive_english_summary TEXT DEFAULT '',
                    report_json     TEXT NOT NULL,
                    source_cv       TEXT DEFAULT '',
                    created_at      TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS report_evaluations (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_id       INTEGER NOT NULL,
                    job_rank        INTEGER DEFAULT 1,
                    job_id          TEXT NOT NULL,
                    job_title       TEXT NOT NULL,
                    company         TEXT DEFAULT '',
                    location        TEXT DEFAULT '',
                    source_url      TEXT DEFAULT '',
                    agent_match_score REAL DEFAULT 0.0,
                    agent_skills_score REAL DEFAULT 0.0,
                    agent_seniority_score REAL DEFAULT 0.0,
                    agent_gap_points_to_100 REAL DEFAULT 0.0,
                    matched_skills  TEXT DEFAULT '',
                    missing_skills  TEXT DEFAULT '',
                    scoring_rationale TEXT DEFAULT '',
                    exact_action_to_100 TEXT DEFAULT '',
                    cover_letter    TEXT DEFAULT '',
                    linkedin_pitch  TEXT DEFAULT '',
                    FOREIGN KEY (report_id) REFERENCES reports(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS partition_summaries (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    total_jobs      INTEGER DEFAULT 0,
                    total_remote    INTEGER DEFAULT 0,
                    summary_json    TEXT NOT NULL,
                    updated_at      TEXT DEFAULT (datetime('now'))
                );

                CREATE INDEX IF NOT EXISTS idx_jobs_country ON jobs(country);
                CREATE INDEX IF NOT EXISTS idx_jobs_normalized_country ON jobs(normalized_country);
                CREATE INDEX IF NOT EXISTS idx_jobs_is_remote ON jobs(is_remote);
                CREATE INDEX IF NOT EXISTS idx_jobs_experience_level ON jobs(experience_level);
                CREATE INDEX IF NOT EXISTS idx_jobs_source_api ON jobs(source_api);
                CREATE INDEX IF NOT EXISTS idx_jobs_title ON jobs(title);
                CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company);
                CREATE INDEX IF NOT EXISTS idx_skills_name_lower ON skills(name_lower);
                CREATE INDEX IF NOT EXISTS idx_candidates_name ON candidates(full_name);
                CREATE INDEX IF NOT EXISTS idx_candidates_domain ON candidates(primary_domain);
                CREATE INDEX IF NOT EXISTS idx_reports_candidate ON reports(candidate_name);
                CREATE INDEX IF NOT EXISTS idx_evaluations_report ON report_evaluations(report_id);

                CREATE VIRTUAL TABLE IF NOT EXISTS jobs_fts USING fts5(
                    job_id_ref,
                    title,
                    company,
                    cleaned_description,
                    content='jobs',
                    content_rowid='id',
                    tokenize='porter unicode61'
                );

                CREATE TRIGGER IF NOT EXISTS jobs_ai AFTER INSERT ON jobs BEGIN
                    INSERT INTO jobs_fts(rowid, job_id_ref, title, company, cleaned_description)
                    VALUES (new.id, new.job_id, new.title, new.company, new.cleaned_description);
                END;

                CREATE TRIGGER IF NOT EXISTS jobs_ad AFTER DELETE ON jobs BEGIN
                    INSERT INTO jobs_fts(jobs_fts, rowid, job_id_ref, title, company, cleaned_description)
                    VALUES ('delete', old.id, old.job_id, old.title, old.company, old.cleaned_description);
                END;

                CREATE TRIGGER IF NOT EXISTS jobs_au AFTER UPDATE ON jobs BEGIN
                    INSERT INTO jobs_fts(jobs_fts, rowid, job_id_ref, title, company, cleaned_description)
                    VALUES ('delete', old.id, old.job_id, old.title, old.company, old.cleaned_description);
                    INSERT INTO jobs_fts(rowid, job_id_ref, title, company, cleaned_description)
                    VALUES (new.id, new.job_id, new.title, new.company, new.cleaned_description);
                END;
            """)
            for col in ["cover_letter", "linkedin_pitch"]:
                try:
                    conn.execute(f"ALTER TABLE report_evaluations ADD COLUMN {col} TEXT DEFAULT ''")
                except Exception:
                    pass
            for sql_stmt in [
                "ALTER TABLE candidates ADD COLUMN external_id TEXT DEFAULT ''",
                "ALTER TABLE jobs ADD COLUMN signature_hash TEXT DEFAULT ''",
                "ALTER TABLE jobs ADD COLUMN status TEXT DEFAULT 'active'",
                "ALTER TABLE jobs ADD COLUMN last_verified_at TEXT DEFAULT ''",
                "ALTER TABLE reports ADD COLUMN job_seeker_id TEXT DEFAULT ''",
                "CREATE INDEX IF NOT EXISTS idx_candidates_external_id ON candidates(external_id)",
                "CREATE INDEX IF NOT EXISTS idx_jobs_signature_hash ON jobs(signature_hash)",
                "CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)",
                "CREATE INDEX IF NOT EXISTS idx_jobs_active_geo ON jobs(normalized_country, is_remote) WHERE status = 'active'",
                "CREATE INDEX IF NOT EXISTS idx_jobs_updated_at ON jobs(updated_at)",
                "CREATE INDEX IF NOT EXISTS idx_reports_job_seeker_id ON reports(job_seeker_id)",
            ]:
                try:
                    conn.execute(sql_stmt)
                except Exception:
                    pass
            try:
                conn.execute("UPDATE jobs SET status = 'active' WHERE status IS NULL OR status = ''")
            except Exception:
                pass

    def bootstrap_if_empty(self, json_path: Optional[str] = None) -> int:
        """Auto-hydrates jobs.db from processed jobs_dataset.json on fresh clones where SQLite is empty."""
        try:
            with self._get_conn() as conn:
                cnt = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            if cnt > 0:
                return 0
            target_json = json_path or os.path.join(os.path.dirname(self.db_path), "jobs_dataset.json")
            if os.path.exists(target_json):
                with open(target_json, "r", encoding="utf-8") as f:
                    jobs = json.load(f)
                if jobs:
                    new_cnt, _ = self.bulk_import_jobs(jobs, show_progress=False)
                    print(f"🗄️ [Auto-Bootstrap] Hydrated empty database with {new_cnt} active jobs from {target_json}")
                    return new_cnt
        except Exception as e:
            print(f"⚠️ [Bootstrap Notice]: {e}")
        return 0

    def vacuum(self):
        """Reclaims unused space in the database file."""
        with self._get_conn() as conn:
            conn.execute("VACUUM")

    def rebuild_fts(self):
        """Rebuilds the full-text search index."""
        with self._get_conn() as conn:
            conn.execute("INSERT INTO jobs_fts(jobs_fts) VALUES('rebuild')")

    def get_skills_for_job(self, job_internal_id: int, conn: sqlite3.Connection) -> List[str]:
        """Returns list of skill names for a given job's internal ID."""
        rows = conn.execute("""
            SELECT s.name FROM skills s
            INNER JOIN job_skills js ON s.id = js.skill_id
            WHERE js.job_id = ?
            ORDER BY s.name
        """, (job_internal_id,)).fetchall()
        return [row["name"] for row in rows]

    def _rows_to_dicts_bulk(self, conn: sqlite3.Connection, rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
        """
        Converts a batch of job rows into dicts with skills resolved in a SINGLE SQL query,
        eliminating the N+1 query bottleneck.
        """
        if not rows:
            return []

        skills_by_job: Dict[int, List[str]] = defaultdict(list)

        if len(rows) > 300:
            skill_rows = conn.execute("""
                SELECT js.job_id, s.name
                FROM job_skills js
                INNER JOIN skills s ON s.id = js.skill_id
                ORDER BY s.name
            """).fetchall()
        else:
            ids = [r["id"] for r in rows]
            placeholders = ",".join("?" for _ in ids)
            skill_rows = conn.execute(f"""
                SELECT js.job_id, s.name
                FROM job_skills js
                INNER JOIN skills s ON s.id = js.skill_id
                WHERE js.job_id IN ({placeholders})
                ORDER BY s.name
            """, ids).fetchall()

        for sr in skill_rows:
            skills_by_job[sr["job_id"]].append(sr["name"])

        results: List[Dict[str, Any]] = []
        for row in rows:
            d = dict(row)
            internal_id = d.pop("id", None)
            d["required_skills"] = skills_by_job.get(internal_id, [])
            d["is_remote"] = bool(d.get("is_remote", 0))
            d.pop("created_at", None)
            d.pop("updated_at", None)
            results.append(d)
        return results

    def _row_to_dict(self, conn: sqlite3.Connection, row: sqlite3.Row) -> Dict[str, Any]:
        """Converts a database row to a dict matching the JSON schema."""
        d = dict(row)
        d["required_skills"] = self.get_skills_for_job(d["id"], conn)
        d["is_remote"] = bool(d.get("is_remote", 0))
        d.pop("id", None)
        d.pop("created_at", None)
        d.pop("updated_at", None)
        return d
