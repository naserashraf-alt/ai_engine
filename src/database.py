"""
=============================================================================
src/database.py - Central Relational Database Engine (SQLite & FTS5)
=============================================================================

Purpose:
- Manages the central jobs database (jobs.db) with high-speed indexed queries
  and real-time FTS5 full-text search.
- Handles atomic operations, WAL mode concurrency, and relational mapping.

Managed Tables:
1. jobs: Active job records, metadata, country partitions, and remote work modes.
2. skills & job_skills: Relational taxonomy mapping jobs to extracted skills.
3. candidates: Extracted CV profiles and candidate attributes.
4. reports & report_evaluations: Career advisor reports, match scores, and gap milestones.
5. jobs_fts: Real-time Porter-tokenized FTS5 full-text search index.

Dependencies:
- Calls: config.py
- Imported in: src/matcher.py, src/api_server.py, app.py, run_agent.py, scripts/*
=============================================================================
"""

import os
import re
import json
import sqlite3
import hashlib
from typing import List, Dict, Any, Optional, Tuple
from contextlib import contextmanager
from datetime import datetime

try:
    from config import DB_PATH
except ImportError:
    DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "processed", "jobs.db")


class JobsDatabase:
    """SQLite database manager for the jobs dataset."""

    DEFAULT_DB_PATH = DB_PATH

    COUNTRY_ALIAS_MAP = {
        "egypt": "Egypt", "cairo": "Egypt", "alexandria": "Egypt",
        "saudi": "Saudi_Arabia", "saudi arabia": "Saudi_Arabia",
        "saudi_arabia": "Saudi_Arabia", "ksa": "Saudi_Arabia", "riyadh": "Saudi_Arabia",
        "uae": "UAE", "dubai": "UAE", "emirates": "UAE",
        "germany": "Germany", "berlin": "Germany", "munich": "Germany",
        "uk": "United_Kingdom", "united kingdom": "United_Kingdom",
        "united_kingdom": "United_Kingdom", "london": "United_Kingdom",
        "france": "France", "paris": "France",
        "usa": "USA", "us": "USA", "united states": "USA",
        "netherlands": "Netherlands", "holland": "Netherlands", "amsterdam": "Netherlands",
        "switzerland": "Switzerland", "zurich": "Switzerland",
        "global_remote": "Global_Remote", "other_international": "Other_International",
    }

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or self.DEFAULT_DB_PATH
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._matching_cache: Dict[str, List[Dict[str, Any]]] = {}
        self._cache_version: int = 0
        self._last_data_version: Optional[int] = None
        self._init_db()

    def _invalidate_cache(self):
        """Invalidates in-memory matching read cache upon writes or deletes."""
        self._matching_cache.clear()
        self._cache_version += 1
        self._last_data_version = None

    @staticmethod
    def compute_signature_hash(title: str, company: str) -> str:
        """Computes a canonical MD5 signature on normalized (Title + Company) to prevent cross-platform duplicates."""
        t = re.sub(r'[^a-z0-9\u0600-\u06ff]+', ' ', (title or "").lower()).strip()
        c = re.sub(r'[^a-z0-9\u0600-\u06ff]+', ' ', (company or "").lower()).strip()
        if not t or not c:
            return ""
        return hashlib.md5(f"{t}|{c}".encode("utf-8")).hexdigest()[:16]

    @contextmanager
    def _get_conn(self):
        """Context manager for fast SQLite connections with optimized session pragmas."""
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA cache_size=-32000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        """Creates all tables, migrations, and indexes if they don't exist."""
        with self._get_conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                -- ============================================================
                -- Main Jobs Table
                -- ============================================================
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
                    
                    -- Partition metadata (auto-computed)
                    normalized_country TEXT DEFAULT '',
                    is_remote       INTEGER DEFAULT 0,
                    work_mode       TEXT DEFAULT 'On-site',
                    
                    -- Timestamps
                    created_at      TEXT DEFAULT (datetime('now')),
                    updated_at      TEXT DEFAULT (datetime('now'))
                );

                -- ============================================================
                -- Skills Table (Many-to-Many with Jobs)
                -- ============================================================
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

                -- ============================================================
                -- Sources Table (Track scraping sources metadata)
                -- ============================================================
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

                -- ============================================================
                -- Candidates Table (Extracted CV Profiles)
                -- ============================================================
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

                -- ============================================================
                -- Career Agent Reports Table
                -- ============================================================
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

                -- ============================================================
                -- Job Evaluations Table (Relational breakdown of report evaluations)
                -- ============================================================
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

                -- ============================================================
                -- Partitions Metadata Summary Table
                -- ============================================================
                CREATE TABLE IF NOT EXISTS partition_summaries (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    total_jobs      INTEGER DEFAULT 0,
                    total_remote    INTEGER DEFAULT 0,
                    summary_json    TEXT NOT NULL,
                    updated_at      TEXT DEFAULT (datetime('now'))
                );

                -- ============================================================
                -- Indexes for Fast Queries
                -- ============================================================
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

                -- Full-Text Search index on title + description + company
                CREATE VIRTUAL TABLE IF NOT EXISTS jobs_fts USING fts5(
                    job_id_ref,
                    title,
                    company,
                    cleaned_description,
                    content='jobs',
                    content_rowid='id',
                    tokenize='porter unicode61'
                );

                -- Triggers to keep FTS in sync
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
            # Ensure schema migrations for cover_letter, linkedin_pitch, external_id, lifecycle & deduplication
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

    # ==============================================================
    # CRUD Operations
    # ==============================================================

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

    def upsert_job(
        self,
        job: Dict[str, Any],
        conn: Optional[sqlite3.Connection] = None,
        skill_cache: Optional[Dict[str, int]] = None
    ) -> bool:
        """
        Insert or update a single job record with cross-platform signature deduplication
        and batch skill insertion. Returns True if new, False if updated.
        """
        def _do_upsert(c: sqlite3.Connection) -> bool:
            job_id = self._to_str(job.get("job_id", ""))
            title = self._to_str(job.get("title", ""))
            company = self._to_str(job.get("company", ""))
            
            if not job_id:
                job_id = f"auto_{hashlib.md5((title + company).encode()).hexdigest()[:12]}"

            sig_hash = self._to_str(job.get("signature_hash", "")) or self.compute_signature_hash(title, company)
            location = self._to_str(job.get("location", ""))
            country = self._to_str(job.get("country", ""))
            category = self._to_str(job.get("category", ""))
            experience_level = self._to_str(job.get("experience_level", "Mid-Level"), "Mid-Level")
            job_type = self._to_str(job.get("job_type", "Full-time"), "Full-time")
            source_url = self._to_str(job.get("source_url", ""))
            source_api = self._to_str(job.get("source_api", ""))
            cleaned_description = self._to_str(job.get("cleaned_description", ""))
            original_description = self._to_str(job.get("original_description", ""))
            posted_at = self._to_str(job.get("posted_at", job.get("date_posted", "")))
            normalized_country = self._to_str(job.get("normalized_country", ""))
            status_val = self._to_str(job.get("status", "active"), "active") or "active"
            
            # Boolean/Integer is_remote
            is_remote_raw = job.get("is_remote", False)
            if isinstance(is_remote_raw, str):
                is_remote_val = 1 if is_remote_raw.lower() in ("true", "1", "yes", "remote") else 0
            else:
                is_remote_val = 1 if bool(is_remote_raw) else 0

            work_mode = self._to_str(job.get("work_mode", "On-site"), "On-site")

            # Check if exists by job_id OR cross-platform signature_hash
            existing = c.execute("SELECT id FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if not existing and sig_hash:
                existing = c.execute(
                    "SELECT id FROM jobs WHERE signature_hash = ? AND signature_hash != '' LIMIT 1",
                    (sig_hash,)
                ).fetchone()

            if existing:
                c.execute("""
                    UPDATE jobs SET
                        title = ?, company = ?, location = ?, country = ?,
                        category = ?, experience_level = ?, job_type = ?,
                        source_url = ?, source_api = ?,
                        cleaned_description = ?, original_description = ?,
                        posted_at = ?, normalized_country = ?,
                        is_remote = ?, work_mode = ?,
                        signature_hash = ?, status = ?,
                        last_verified_at = datetime('now'),
                        updated_at = datetime('now')
                    WHERE id = ?
                """, (
                    title, company, location, country,
                    category, experience_level, job_type,
                    source_url, source_api,
                    cleaned_description, original_description,
                    posted_at, normalized_country,
                    is_remote_val, work_mode,
                    sig_hash, status_val, existing["id"]
                ))
                row_id = existing["id"]
                is_new = False
            else:
                cursor = c.execute("""
                    INSERT INTO jobs (
                        job_id, title, company, location, country,
                        category, experience_level, job_type,
                        source_url, source_api,
                        cleaned_description, original_description,
                        posted_at, normalized_country, is_remote, work_mode,
                        signature_hash, status, last_verified_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
                """, (
                    job_id, title, company, location, country,
                    category, experience_level, job_type,
                    source_url, source_api,
                    cleaned_description, original_description,
                    posted_at, normalized_country, is_remote_val,
                    work_mode, sig_hash, status_val
                ))
                row_id = cursor.lastrowid
                is_new = True

            # Handle skills (many-to-many) via in-memory cache + executemany batching
            skills = job.get("required_skills") or job.get("skills") or []
            if isinstance(skills, str):
                skills = [s.strip() for s in skills.split(",") if s.strip()]
            elif not isinstance(skills, list):
                skills = []

            if skills and row_id:
                c.execute("DELETE FROM job_skills WHERE job_id = ?", (row_id,))
                skill_pairs = []
                for skill_name in skills:
                    skill_name = str(skill_name).strip()
                    if not skill_name:
                        continue
                    skill_lower = skill_name.lower()
                    sid = skill_cache.get(skill_lower) if skill_cache is not None else None
                    if sid is None:
                        c.execute("INSERT OR IGNORE INTO skills (name, name_lower) VALUES (?, ?)", (skill_name, skill_lower))
                        skill_row = c.execute("SELECT id FROM skills WHERE name_lower = ?", (skill_lower,)).fetchone()
                        if skill_row:
                            sid = skill_row["id"]
                            if skill_cache is not None:
                                skill_cache[skill_lower] = sid
                    if sid is not None:
                        skill_pairs.append((row_id, sid))
                if skill_pairs:
                    c.executemany("INSERT OR IGNORE INTO job_skills (job_id, skill_id) VALUES (?, ?)", skill_pairs)

            return is_new

        if conn:
            return _do_upsert(conn)
        else:
            with self._get_conn() as c:
                res = _do_upsert(c)
            self._invalidate_cache()
            return res

    def bulk_import_jobs(self, jobs: List[Dict[str, Any]], show_progress: bool = True) -> Tuple[int, int]:
        """
        Bulk import a list of job dicts into the database inside one transaction
        using an in-memory skill ID cache. Returns (new_count, updated_count).
        """
        new_count = 0
        updated_count = 0
        total = len(jobs)

        with self._get_conn() as conn:
            skill_rows = conn.execute("SELECT id, name_lower FROM skills").fetchall()
            skill_cache: Dict[str, int] = {r["name_lower"]: r["id"] for r in skill_rows}

            for idx, job in enumerate(jobs):
                is_new = self.upsert_job(job, conn=conn, skill_cache=skill_cache)
                if is_new:
                    new_count += 1
                else:
                    updated_count += 1

                if show_progress and (idx + 1) % 500 == 0:
                    print(f"  ⏳ Imported {idx + 1}/{total} jobs... ({new_count} new, {updated_count} updated)")

        self._invalidate_cache()
        if show_progress:
            print(f"  ✅ Import complete: {new_count} new + {updated_count} updated = {total} total processed")

        return new_count, updated_count

    def delete_job(self, job_id: str) -> bool:
        """Delete a job by its job_id. Returns True if deleted."""
        with self._get_conn() as conn:
            cursor = conn.execute("DELETE FROM jobs WHERE job_id = ?", (job_id,))
            deleted = cursor.rowcount > 0
        if deleted:
            self._invalidate_cache()
        return deleted

    def delete_jobs_batch(self, job_ids: List[str]) -> int:
        """Delete multiple jobs by job_id in a single batched statement."""
        if not job_ids:
            return 0
        with self._get_conn() as conn:
            deleted = 0
            for i in range(0, len(job_ids), 500):
                chunk = job_ids[i:i + 500]
                placeholders = ",".join("?" for _ in chunk)
                cursor = conn.execute(f"DELETE FROM jobs WHERE job_id IN ({placeholders})", chunk)
                deleted += cursor.rowcount
        self._invalidate_cache()
        return deleted

    def soft_delete_jobs_batch(self, job_ids: List[str], new_status: str = "closed") -> int:
        """Marks expired/closed jobs with status='closed' while preserving audit history."""
        if not job_ids:
            return 0
        with self._get_conn() as conn:
            updated = 0
            for i in range(0, len(job_ids), 500):
                chunk = job_ids[i:i + 500]
                placeholders = ",".join("?" for _ in chunk)
                cursor = conn.execute(
                    f"UPDATE jobs SET status = ?, last_verified_at = datetime('now'), updated_at = datetime('now') WHERE job_id IN ({placeholders})",
                    [new_status] + chunk
                )
                updated += cursor.rowcount
        self._invalidate_cache()
        return updated

    # ==============================================================
    # Query Operations
    # ==============================================================

    def get_total_count(self, active_only: bool = True) -> int:
        """Returns total number of active jobs in the database."""
        with self._get_conn() as conn:
            where = "WHERE status = 'active'" if active_only else ""
            row = conn.execute(f"SELECT COUNT(*) as cnt FROM jobs {where}").fetchone()
            return row["cnt"]

    def get_all_jobs(self, limit: Optional[int] = None, active_only: bool = True) -> List[Dict[str, Any]]:
        """Returns all jobs as a list of dicts (with skills resolved in 1 bulk query)."""
        where = "WHERE status = 'active'" if active_only else ""
        with self._get_conn() as conn:
            if limit:
                rows = conn.execute(f"SELECT * FROM jobs {where} ORDER BY id LIMIT ?", (limit,)).fetchall()
            else:
                rows = conn.execute(f"SELECT * FROM jobs {where} ORDER BY id").fetchall()
            return self._rows_to_dicts_bulk(conn, rows)

    def get_jobs_by_country(self, normalized_country: str) -> List[Dict[str, Any]]:
        """Returns active jobs filtered by normalized country."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE normalized_country = ? AND status = 'active' ORDER BY id",
                (normalized_country,)
            ).fetchall()
            return self._rows_to_dicts_bulk(conn, rows)

    def get_remote_jobs(self) -> List[Dict[str, Any]]:
        """Returns all active remote jobs."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE is_remote = 1 AND status = 'active' ORDER BY id"
            ).fetchall()
            return self._rows_to_dicts_bulk(conn, rows)

    def get_jobs_by_source(self, source_api: str) -> List[Dict[str, Any]]:
        """Returns active jobs filtered by source API."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE source_api = ? AND status = 'active' ORDER BY id",
                (source_api,)
            ).fetchall()
            return self._rows_to_dicts_bulk(conn, rows)

    @classmethod
    def _build_geo_conditions(
        cls,
        country: Optional[str] = None,
        remote_only: bool = False,
        normalized_country: Optional[str] = None,
        table_alias: str = ""
    ) -> Tuple[List[str], List[Any]]:
        """Builds shared SQL geographic & remote conditions safely without misclassifying unknown countries."""
        prefix = f"{table_alias}." if table_alias else ""
        conditions = [f"{prefix}status = 'active'"]
        params: List[Any] = []

        if remote_only or (country and country.lower().strip() == "remote"):
            conditions.append(f"{prefix}is_remote = 1")
        elif normalized_country:
            conditions.append(f"{prefix}normalized_country = ?")
            params.append(normalized_country)
        elif country and country.strip():
            key = country.lower().strip()
            mapped = cls.COUNTRY_ALIAS_MAP.get(key)
            if mapped:
                conditions.append(f"{prefix}normalized_country = ?")
                params.append(mapped)
            else:
                conditions.append(f"(LOWER({prefix}normalized_country) = LOWER(?) OR LOWER({prefix}location) LIKE ?)")
                params.extend([country.strip(), f"%{country.strip().lower()}%"])

        return conditions, params

    @staticmethod
    def _sanitize_fts5_query(query: str) -> str:
        """Wraps alphanumeric tokens in double quotes so FTS5 operators never trigger syntax errors."""
        tokens = [t.strip() for t in re.split(r'\s+', (query or "").strip()) if t.strip()]
        safe_tokens = []
        for tok in tokens:
            # Strip punctuation that breaks FTS5 unicode61 tokenization while preserving words
            alnum_parts = re.findall(r'[A-Za-z0-9\u0600-\u06ff]+', tok)
            for part in alnum_parts:
                escaped = part.replace('"', '""')
                safe_tokens.append(f'"{escaped}"')
        return " ".join(safe_tokens)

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

    def search_jobs(
        self,
        query: str,
        limit: int = 50,
        country: Optional[str] = None,
        remote_only: bool = False,
        normalized_country: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Full-text & tech-symbol-safe search across active jobs with optional geo/remote filtering.
        Handles special tech tokens (.NET, C++, C#, Node.js, front-end) without FTS5 syntax errors.
        """
        raw_q = (query or "").strip()
        if not raw_q:
            return self.get_jobs_for_matching(
                country=country,
                remote_only=remote_only,
                normalized_country=normalized_country
            )[:limit]

        conditions, params = self._build_geo_conditions(
            country=country,
            remote_only=remote_only,
            normalized_country=normalized_country,
            table_alias="j"
        )
        raw_tokens = [t for t in re.split(r'\s+', raw_q) if t]
        has_special_symbols = any(re.search(r'[.+#/\-]', tok) for tok in raw_tokens)
        fts_query = self._sanitize_fts5_query(raw_q)

        with self._get_conn() as conn:
            # If symbols like .NET, C++, C#, front-end are present, FTS5 tokenizer strips punctuation
            # and loses precision or errors out -> perform accurate case-insensitive SQL + skill match.
            if has_special_symbols or not fts_query:
                sym_conds = list(conditions)
                sym_params = list(params)
                for tok in raw_tokens:
                    like_pat = f"%{tok.lower()}%"
                    sym_conds.append(
                        "("
                        "LOWER(j.title) LIKE ? OR "
                        "LOWER(j.company) LIKE ? OR "
                        "LOWER(j.cleaned_description) LIKE ? OR "
                        "EXISTS (SELECT 1 FROM job_skills js JOIN skills s ON s.id = js.skill_id "
                        "WHERE js.job_id = j.id AND LOWER(s.name) LIKE ?)"
                        ")"
                    )
                    sym_params.extend([like_pat, like_pat, like_pat, like_pat])

                where_sql = " AND ".join(sym_conds)
                rows = conn.execute(f"""
                    SELECT j.* FROM jobs j
                    WHERE {where_sql}
                    ORDER BY j.posted_at DESC, j.id DESC
                    LIMIT ?
                """, (*sym_params, limit)).fetchall()
                return self._rows_to_dicts_bulk(conn, rows)

            # Standard fast FTS5 search with quoted tokens + OperationalError LIKE fallback
            try:
                fts_conds = list(conditions) + ["jobs_fts MATCH ?"]
                fts_params = list(params) + [fts_query, limit]
                where_sql = " AND ".join(fts_conds)
                rows = conn.execute(f"""
                    SELECT j.* FROM jobs j
                    INNER JOIN jobs_fts fts ON j.id = fts.rowid
                    WHERE {where_sql}
                    ORDER BY rank
                    LIMIT ?
                """, fts_params).fetchall()
                return self._rows_to_dicts_bulk(conn, rows)
            except sqlite3.OperationalError:
                fb_conds = list(conditions)
                fb_params = list(params)
                for tok in raw_tokens:
                    like_pat = f"%{tok.lower()}%"
                    fb_conds.append("(LOWER(j.title) LIKE ? OR LOWER(j.company) LIKE ? OR LOWER(j.cleaned_description) LIKE ?)")
                    fb_params.extend([like_pat, like_pat, like_pat])
                where_sql = " AND ".join(fb_conds)
                rows = conn.execute(f"""
                    SELECT j.* FROM jobs j
                    WHERE {where_sql}
                    ORDER BY j.id DESC
                    LIMIT ?
                """, (*fb_params, limit)).fetchall()
                return self._rows_to_dicts_bulk(conn, rows)

    def get_jobs_for_matching(
        self,
        country: Optional[str] = None,
        remote_only: bool = False,
        normalized_country: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        High-performance projection & cached retrieval for the Matching Engine:
        - Uses column projection (skips large unused original_description blobs).
        - Eliminates N+1 skill queries via 1 bulk JOIN fetch.
        - Uses in-memory read cache invalidated automatically on local writes or external mtime changes.
        """
        cache_key = f"{normalized_country or country or 'ALL'}|{bool(remote_only)}"
        self._sync_cache_with_external_writes()
        if cache_key in self._matching_cache:
            return self._matching_cache[cache_key]

        with self._get_conn() as conn:
            conditions, params = self._build_geo_conditions(
                country=country,
                remote_only=remote_only,
                normalized_country=normalized_country,
                table_alias=""
            )

            where_clause = " AND ".join(conditions)
            # Projection Pushdown: omit heavy original_description blob during matching
            rows = conn.execute(f"""
                SELECT id, job_id, title, company, location, country, category,
                       experience_level, job_type, source_url, source_api,
                       cleaned_description, posted_at, normalized_country,
                       is_remote, work_mode, status, last_verified_at, signature_hash
                FROM jobs
                WHERE {where_clause}
                ORDER BY id
            """, params).fetchall()

            results = self._rows_to_dicts_bulk(conn, rows)
            self._matching_cache[cache_key] = results
            self._last_data_version = self._current_db_mtime_sig()
            return results

    def get_changed_jobs_since(self, since_iso: str, limit: int = 500) -> List[Dict[str, Any]]:
        """Incremental CDC sync helper returning active and closed jobs updated since `since_iso`."""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT id, job_id, title, company, location, country, category,
                       experience_level, job_type, source_url, source_api,
                       cleaned_description, posted_at, normalized_country,
                       is_remote, work_mode, status, last_verified_at, updated_at
                FROM jobs
                WHERE updated_at >= ?
                ORDER BY updated_at ASC
                LIMIT ?
            """, (since_iso, limit)).fetchall()
            return self._rows_to_dicts_bulk(conn, rows)

    def backfill_signature_hashes(self) -> int:
        """Backfills signature_hash on existing rows that do not have one yet."""
        with self._get_conn() as conn:
            rows = conn.execute("SELECT id, title, company FROM jobs WHERE signature_hash IS NULL OR signature_hash = ''").fetchall()
            updates = []
            for r in rows:
                sig = self.compute_signature_hash(r["title"], r["company"])
                if sig:
                    updates.append((sig, r["id"]))
            if updates:
                conn.executemany("UPDATE jobs SET signature_hash = ? WHERE id = ?", updates)
            return len(updates)

    # ==============================================================
    # Statistics & Analytics
    # ==============================================================

    def get_stats(self) -> Dict[str, Any]:
        """Returns comprehensive database statistics (for active jobs)."""
        with self._get_conn() as conn:
            total = conn.execute("SELECT COUNT(*) as cnt FROM jobs WHERE status = 'active'").fetchone()["cnt"]
            closed_count = conn.execute("SELECT COUNT(*) as cnt FROM jobs WHERE status != 'active'").fetchone()["cnt"]
            remote = conn.execute("SELECT COUNT(*) as cnt FROM jobs WHERE is_remote = 1 AND status = 'active'").fetchone()["cnt"]
            unique_skills = conn.execute("SELECT COUNT(*) as cnt FROM skills").fetchone()["cnt"]
            unique_companies = conn.execute("SELECT COUNT(DISTINCT company) as cnt FROM jobs WHERE status = 'active'").fetchone()["cnt"]

            # By country
            country_rows = conn.execute("""
                SELECT normalized_country, COUNT(*) as cnt 
                FROM jobs WHERE status = 'active'
                GROUP BY normalized_country 
                ORDER BY cnt DESC
            """).fetchall()
            by_country = {row["normalized_country"] or "Unknown": row["cnt"] for row in country_rows}

            # By experience level
            level_rows = conn.execute("""
                SELECT experience_level, COUNT(*) as cnt 
                FROM jobs WHERE status = 'active'
                GROUP BY experience_level 
                ORDER BY cnt DESC
            """).fetchall()
            by_level = {row["experience_level"]: row["cnt"] for row in level_rows}

            # By source
            source_rows = conn.execute("""
                SELECT source_api, COUNT(*) as cnt 
                FROM jobs WHERE status = 'active'
                GROUP BY source_api 
                ORDER BY cnt DESC
            """).fetchall()
            by_source = {row["source_api"]: row["cnt"] for row in source_rows}

            # Top skills
            top_skills_rows = conn.execute("""
                SELECT s.name, COUNT(js.job_id) as usage_count
                FROM skills s
                INNER JOIN job_skills js ON s.id = js.skill_id
                GROUP BY s.id
                ORDER BY usage_count DESC
                LIMIT 30
            """).fetchall()
            top_skills = {row["name"]: row["usage_count"] for row in top_skills_rows}

            return {
                "total_jobs": total,
                "closed_jobs": closed_count,
                "total_remote": remote,
                "total_onsite": total - remote,
                "unique_skills": unique_skills,
                "unique_companies": unique_companies,
                "by_country": by_country,
                "by_experience_level": by_level,
                "by_source": by_source,
                "top_skills": top_skills,
                "db_path": self.db_path,
                "db_size_mb": round(os.path.getsize(self.db_path) / (1024 * 1024), 2) if os.path.exists(self.db_path) else 0
            }

    def get_skills_for_job(self, job_internal_id: int, conn: sqlite3.Connection) -> List[str]:
        """Returns list of skill names for a given job's internal ID."""
        rows = conn.execute("""
            SELECT s.name FROM skills s
            INNER JOIN job_skills js ON s.id = js.skill_id
            WHERE js.job_id = ?
            ORDER BY s.name
        """, (job_internal_id,)).fetchall()
        return [row["name"] for row in rows]

    # ==============================================================
    # Export Operations (DB → JSON)
    # ==============================================================

    def export_to_json(self, output_path: str, country: Optional[str] = None, remote_only: bool = False) -> int:
        """
        Export jobs from the database back to JSON format.
        Useful for backward compatibility and data portability.
        Returns the number of jobs exported.
        """
        if remote_only:
            jobs = self.get_remote_jobs()
        elif country:
            jobs = self.get_jobs_by_country(country)
        else:
            jobs = self.get_all_jobs()

        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(jobs, f, ensure_ascii=False, indent=2)

        return len(jobs)

    def export_partitioned(self, base_dir: Optional[str] = None) -> Dict[str, int]:
        """
        Export all country partitions + all_remote + gulf_region to by_country/ directory.
        Returns dict of filename → count.
        """
        if not base_dir:
            base_dir = os.path.join(os.path.dirname(self.db_path), "by_country")
        os.makedirs(base_dir, exist_ok=True)

        country_files = {
            "Egypt": "jobs_egypt.json",
            "Saudi_Arabia": "jobs_saudi_arabia.json",
            "UAE": "jobs_uae.json",
            "Germany": "jobs_germany.json",
            "United_Kingdom": "jobs_united_kingdom.json",
            "France": "jobs_france.json",
            "Switzerland": "jobs_switzerland.json",
            "Netherlands": "jobs_netherlands.json",
            "USA": "jobs_usa.json",
            "Global_Remote": "jobs_global_remote.json",
            "Other_International": "jobs_other_international.json",
        }

        results = {}
        for country_key, filename in country_files.items():
            jobs = self.get_jobs_by_country(country_key)
            path = os.path.join(base_dir, filename)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(jobs, f, ensure_ascii=False, indent=2)
            results[filename] = len(jobs)

        # All remote
        remote_jobs = self.get_remote_jobs()
        path = os.path.join(base_dir, "jobs_all_remote.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(remote_jobs, f, ensure_ascii=False, indent=2)
        results["jobs_all_remote.json"] = len(remote_jobs)

        # Gulf region
        saudi_jobs = self.get_jobs_by_country("Saudi_Arabia")
        uae_jobs = self.get_jobs_by_country("UAE")
        gulf_jobs = saudi_jobs + uae_jobs
        path = os.path.join(base_dir, "jobs_gulf_region.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(gulf_jobs, f, ensure_ascii=False, indent=2)
        results["jobs_gulf_region.json"] = len(gulf_jobs)

        # Summary index
        stats = self.get_stats()
        summary = {
            "total_jobs": stats["total_jobs"],
            "total_remote_jobs": stats["total_remote"],
            "files_breakdown": results,
            "exported_at": datetime.now().isoformat()
        }
        path = os.path.join(base_dir, "summary_index.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        # Also store in partition_summaries table
        self.save_partition_summary(summary)

        return results

    # ==============================================================
    # Candidate Profile Operations (CVs in DB)
    # ==============================================================

    def save_candidate(
        self,
        profile_data: Dict[str, Any],
        source_filename: str = "",
        conn: Optional[sqlite3.Connection] = None,
        external_id: Optional[str] = None
    ) -> int:
        """
        Saves or updates an extracted candidate profile in the candidates table.
        Returns the candidate ID.
        """
        p_info = profile_data.get("personal_info") or {}
        full_name = self._to_str(p_info.get("full_name") or profile_data.get("candidate_name") or "Candidate")
        headline = self._to_str(p_info.get("headline", ""))
        email = self._to_str(p_info.get("email", ""))
        phone = self._to_str(p_info.get("phone", ""))
        location = self._to_str(p_info.get("location", ""))
        primary_domain = self._to_str(profile_data.get("primary_domain", "Software Engineering"))
        seniority = self._to_str(profile_data.get("seniority_level", "Junior"))
        years_exp = float(profile_data.get("total_years_experience") or 0.0)
        summary = self._to_str(profile_data.get("professional_summary", ""))
        ext_id = self._to_str(external_id or profile_data.get("external_id") or "")
        
        flat_skills = profile_data.get("normalized_skills_flat") or []
        skills_str = ", ".join(str(s) for s in flat_skills) if isinstance(flat_skills, list) else str(flat_skills)
        profile_json = json.dumps(profile_data, ensure_ascii=False)

        def _do_save_cand(c: sqlite3.Connection) -> int:
            existing = None
            if ext_id:
                existing = c.execute("SELECT id FROM candidates WHERE external_id = ? AND external_id != ''", (ext_id,)).fetchone()
            if not existing and email:
                existing = c.execute("SELECT id FROM candidates WHERE email = ? AND email != ''", (email,)).fetchone()
            if not existing and full_name and full_name != "Candidate":
                existing = c.execute("SELECT id FROM candidates WHERE full_name = ?", (full_name,)).fetchone()

            if existing:
                cid = existing["id"]
                c.execute("""
                    UPDATE candidates SET
                        external_id = COALESCE(NULLIF(?, ''), external_id),
                        full_name = ?, headline = ?, email = ?, phone = ?,
                        location = ?, primary_domain = ?, seniority_level = ?,
                        total_years_experience = ?, professional_summary = ?,
                        skills_flat = ?, profile_json = ?, source_filename = ?,
                        updated_at = datetime('now')
                    WHERE id = ?
                """, (
                    ext_id, full_name, headline, email, phone, location,
                    primary_domain, seniority, years_exp, summary,
                    skills_str, profile_json, source_filename, cid
                ))
                return cid
            else:
                cursor = c.execute("""
                    INSERT INTO candidates (
                        external_id, full_name, headline, email, phone, location,
                        primary_domain, seniority_level, total_years_experience,
                        professional_summary, skills_flat, profile_json,
                        source_filename
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    ext_id, full_name, headline, email, phone, location,
                    primary_domain, seniority, years_exp, summary,
                    skills_str, profile_json, source_filename
                ))
                return cursor.lastrowid

        if conn:
            return _do_save_cand(conn)
        else:
            with self._get_conn() as c:
                return _do_save_cand(c)

    def get_candidate(self, candidate_id: int) -> Optional[Dict[str, Any]]:
        """Returns a candidate by ID."""
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM candidates WHERE id = ?", (candidate_id,)).fetchone()
            if row:
                d = dict(row)
                d["profile"] = json.loads(d["profile_json"])
                return d
            return None

    def get_candidate_by_external_id(self, external_id: str) -> Optional[Dict[str, Any]]:
        """Returns a candidate record using the backend UUID (external_id)."""
        if not external_id:
            return None
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM candidates WHERE external_id = ? ORDER BY id DESC LIMIT 1", (str(external_id),)).fetchone()
            if row:
                d = dict(row)
                d["profile"] = json.loads(d["profile_json"])
                return d
            return None

    def get_all_candidate_profiles(self, limit: int = 200) -> List[Dict[str, Any]]:
        """Returns stored candidate records including deserialized profile JSON."""
        with self._get_conn() as conn:
            rows = conn.execute("SELECT * FROM candidates ORDER BY updated_at DESC, id DESC LIMIT ?", (limit,)).fetchall()
            results = []
            for row in rows:
                d = dict(row)
                try:
                    d["profile"] = json.loads(d["profile_json"])
                except Exception:
                    d["profile"] = {}
                results.append(d)
            return results

    def get_job_by_id(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Returns a single job record by job_id or numeric primary key."""
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (str(job_id),)).fetchone()
            if not row and str(job_id).isdigit():
                row = conn.execute("SELECT * FROM jobs WHERE id = ?", (int(job_id),)).fetchone()
            return self._row_to_dict(conn, row) if row else None

    def get_all_candidates(self) -> List[Dict[str, Any]]:
        """Returns all candidates."""
        with self._get_conn() as conn:
            rows = conn.execute("SELECT id, full_name, headline, email, primary_domain, seniority_level, total_years_experience, source_filename, created_at FROM candidates ORDER BY id DESC").fetchall()
            return [dict(r) for r in rows]

    # ==============================================================
    # Career Agent Report Operations (Reports in DB)
    # ==============================================================

    def save_report(
        self,
        report_data: Dict[str, Any],
        candidate_profile: Optional[Dict[str, Any]] = None,
        source_cv: str = "",
        job_seeker_id: Optional[str] = None
    ) -> int:
        """
        Saves a CareerAgentReport into the reports table and breaks out
        the job evaluations into report_evaluations.
        Returns report ID.
        """
        rep = report_data.get("career_agent_report") if "career_agent_report" in report_data else report_data
        cand = candidate_profile or report_data.get("candidate_profile") or {}

        cand_name = self._to_str(rep.get("candidate_name") or (cand.get("personal_info") or {}).get("full_name") or "Candidate")
        target_domain = self._to_str(rep.get("target_domain") or cand.get("primary_domain") or "Engineering")
        seniority = self._to_str(rep.get("seniority_assessment", ""))
        arabic_summary = self._to_str(rep.get("executive_arabic_summary", ""))
        english_summary = self._to_str(rep.get("executive_english_summary", ""))
        ext_seeker_id = self._to_str(job_seeker_id or cand.get("external_id") or source_cv)
        
        full_report_wrapper = {
            "candidate_profile": cand,
            "career_agent_report": rep
        }
        report_json = json.dumps(full_report_wrapper, ensure_ascii=False)

        with self._get_conn() as conn:
            cursor = conn.execute("""
                INSERT INTO reports (
                    candidate_name, target_domain, seniority_assessment,
                    executive_arabic_summary, executive_english_summary,
                    report_json, source_cv, job_seeker_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                cand_name, target_domain, seniority,
                arabic_summary, english_summary, report_json, source_cv, ext_seeker_id
            ))
            report_id = cursor.lastrowid

            # Save individual job evaluations using batched executemany
            evals = rep.get("job_evaluations") or []
            if evals:
                eval_rows = [
                    (
                        report_id,
                        int(ev.get("job_rank", 1)),
                        self._to_str(ev.get("job_id", "")),
                        self._to_str(ev.get("job_title", "Software Engineer")),
                        self._to_str(ev.get("company", "")),
                        self._to_str(ev.get("location", "")),
                        self._to_str(ev.get("source_url", "")),
                        float(ev.get("agent_match_score", 0.0)),
                        float(ev.get("agent_skills_score", 0.0)),
                        float(ev.get("agent_seniority_score", 0.0)),
                        float(ev.get("agent_gap_points_to_100", 0.0)),
                        self._to_str(ev.get("matched_skills", [])),
                        self._to_str(ev.get("missing_skills", [])),
                        self._to_str(ev.get("scoring_rationale", "")),
                        self._to_str(ev.get("exact_action_to_100", "")),
                        self._to_str(ev.get("cover_letter", "")),
                        self._to_str(ev.get("linkedin_pitch", ""))
                    )
                    for ev in evals
                ]
                conn.executemany("""
                    INSERT INTO report_evaluations (
                        report_id, job_rank, job_id, job_title, company,
                        location, source_url, agent_match_score,
                        agent_skills_score, agent_seniority_score,
                        agent_gap_points_to_100, matched_skills,
                        missing_skills, scoring_rationale, exact_action_to_100,
                        cover_letter, linkedin_pitch
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, eval_rows)

            # Also ensure candidate is saved if profile is present
            if cand:
                self.save_candidate(cand, source_filename=source_cv, conn=conn, external_id=job_seeker_id)

            return report_id

    def get_latest_report_by_job_seeker_id(self, job_seeker_id: str) -> Optional[Dict[str, Any]]:
        """Fetches the latest saved report directly via indexed job_seeker_id."""
        if not job_seeker_id:
            return None
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT id FROM reports WHERE job_seeker_id = ? OR source_cv = ? ORDER BY id DESC LIMIT 1",
                (str(job_seeker_id), str(job_seeker_id))
            ).fetchone()
            if row:
                return self.get_report(row["id"])
            return None

    def get_all_reports(self) -> List[Dict[str, Any]]:
        """Returns all reports summary list."""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT id, candidate_name, target_domain, seniority_assessment,
                       source_cv, created_at,
                       (SELECT COUNT(*) FROM report_evaluations re WHERE re.report_id = r.id) as evaluations_count,
                       (SELECT MAX(agent_match_score) FROM report_evaluations re WHERE re.report_id = r.id) as top_match_score
                FROM reports r
                ORDER BY id DESC
            """).fetchall()
            return [dict(r) for r in rows]

    def get_report(self, report_id: int) -> Optional[Dict[str, Any]]:
        """Returns full report dict by ID."""
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
            if row:
                d = dict(row)
                d["report"] = json.loads(d["report_json"])
                eval_rows = conn.execute("SELECT * FROM report_evaluations WHERE report_id = ? ORDER BY job_rank", (report_id,)).fetchall()
                d["evaluations"] = [dict(r) for r in eval_rows]
                return d
            return None

    # ==============================================================
    # Partition Summaries
    # ==============================================================

    def save_partition_summary(self, summary_data: Dict[str, Any]):
        """Saves partition metadata summary to database."""
        with self._get_conn() as conn:
            conn.execute("DELETE FROM partition_summaries")
            conn.execute("""
                INSERT INTO partition_summaries (total_jobs, total_remote, summary_json)
                VALUES (?, ?, ?)
            """, (
                int(summary_data.get("total_jobs", 0)),
                int(summary_data.get("total_remote_jobs", 0)),
                json.dumps(summary_data, ensure_ascii=False)
            ))

    def get_partition_summary(self) -> Optional[Dict[str, Any]]:
        """Returns partition summary."""
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM partition_summaries ORDER BY id DESC LIMIT 1").fetchone()
            if row:
                return json.loads(row["summary_json"])
            return None

    # ==============================================================
    # Master JSON Importer
    # ==============================================================

    def import_all_existing_jsons(self, project_root: Optional[str] = None) -> Dict[str, int]:
        """
        Scans all directories for existing JSON files:
        - data/extracted_cvs/*.json -> candidates table
        - data/agent_reports/*.json -> reports table
        - data/processed/by_country/summary_index.json -> partition_summaries table
        Returns counts of records imported.
        """
        if not project_root:
            project_root = os.path.dirname(os.path.dirname(self.db_path))

        counts = {
            "candidates_imported": 0,
            "reports_imported": 0,
            "summaries_imported": 0
        }

        # 1. Extracted CVs
        cvs_dir = os.path.join(project_root, "data", "extracted_cvs")
        if os.path.exists(cvs_dir):
            for fname in os.listdir(cvs_dir):
                if fname.endswith(".json"):
                    fpath = os.path.join(cvs_dir, fname)
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        self.save_candidate(data, source_filename=fname)
                        counts["candidates_imported"] += 1
                    except Exception as e:
                        print(f"⚠️ Error importing candidate {fname}: {e}")

        # 2. Agent Reports
        reports_dir = os.path.join(project_root, "data", "agent_reports")
        if os.path.exists(reports_dir):
            for fname in os.listdir(reports_dir):
                if fname.endswith(".json"):
                    fpath = os.path.join(reports_dir, fname)
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        self.save_report(data, source_cv=fname)
                        counts["reports_imported"] += 1
                    except Exception as e:
                        print(f"⚠️ Error importing report {fname}: {e}")

        # 3. Partition Summary
        summary_path = os.path.join(project_root, "data", "processed", "by_country", "summary_index.json")
        if os.path.exists(summary_path):
            try:
                with open(summary_path, "r", encoding="utf-8") as f:
                    s_data = json.load(f)
                self.save_partition_summary(s_data)
                counts["summaries_imported"] += 1
            except Exception as e:
                print(f"⚠️ Error importing summary: {e}")

        return counts

    # ==============================================================
    # Maintenance Operations
    # ==============================================================

    def vacuum(self):
        """Reclaims unused space in the database file."""
        with self._get_conn() as conn:
            conn.execute("VACUUM")

    def rebuild_fts(self):
        """Rebuilds the full-text search index."""
        with self._get_conn() as conn:
            conn.execute("INSERT INTO jobs_fts(jobs_fts) VALUES('rebuild')")

    # ==============================================================
    # Internal Helpers
    # ==============================================================

    def _rows_to_dicts_bulk(self, conn: sqlite3.Connection, rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
        """
        Converts a batch of job rows into dicts with skills resolved in a SINGLE SQL query,
        completely eliminating the N+1 query bottleneck.
        """
        if not rows:
            return []

        from collections import defaultdict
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
        """Converts a database row to a dict matching the original JSON schema."""
        d = dict(row)
        d["required_skills"] = self.get_skills_for_job(d["id"], conn)
        d["is_remote"] = bool(d.get("is_remote", 0))
        d.pop("id", None)
        d.pop("created_at", None)
        d.pop("updated_at", None)
        return d


# ==============================================================
# Convenience Functions
# ==============================================================

def get_db(db_path: Optional[str] = None) -> JobsDatabase:
    """Factory function to get a database instance."""
    return JobsDatabase(db_path)


def migrate_json_to_db(json_path: str, db_path: Optional[str] = None, partition_data: bool = True) -> JobsDatabase:
    """
    One-shot migration: Imports all jobs from a JSON file into a new SQLite database.
    Optionally applies the country/remote partitioning logic.
    """
    print("=" * 70)
    print("🚀 JSON → SQLite DATABASE MIGRATION")
    print("=" * 70)

    if not os.path.exists(json_path):
        print(f"❌ JSON file not found: {json_path}")
        return None

    # Load JSON data
    print(f"📂 Loading JSON data from: {json_path}")
    with open(json_path, "r", encoding="utf-8") as f:
        jobs = json.load(f)
    print(f"  ├ Loaded {len(jobs)} job records")

    # Apply partition metadata if needed
    if partition_data:
        print("  ├ Computing country/remote partition metadata...")
        from scripts.partition_jobs import detect_country_and_mode
        for job in jobs:
            if not job.get("normalized_country"):
                cntry, is_rem, mode = detect_country_and_mode(job)
                job["normalized_country"] = cntry
                job["is_remote"] = is_rem
                job["work_mode"] = mode

    # Create database and import
    db = JobsDatabase(db_path)
    print(f"  ├ Database file: {db.db_path}")
    print(f"  ├ Importing {len(jobs)} jobs into SQLite...")

    new_count, updated_count = db.bulk_import_jobs(jobs)

    # Stats
    stats = db.get_stats()
    print(f"\n{'=' * 70}")
    print(f"📊 MIGRATION COMPLETE!")
    print(f"  ├ Total Jobs in DB: {stats['total_jobs']}")
    print(f"  ├ Remote Jobs: {stats['total_remote']}")
    print(f"  ├ Unique Skills: {stats['unique_skills']}")
    print(f"  ├ Unique Companies: {stats['unique_companies']}")
    print(f"  ├ DB File Size: {stats['db_size_mb']} MB")
    print(f"  │")
    print(f"  ├ 🌍 By Country:")
    for country, count in stats["by_country"].items():
        print(f"      • {country:<28} : {count:>4} jobs")
    print(f"  │")
    print(f"  ├ 🎯 By Experience Level:")
    for level, count in stats["by_experience_level"].items():
        pct = (count / stats['total_jobs']) * 100 if stats['total_jobs'] > 0 else 0
        print(f"      • {level:<28} : {count:>4} jobs ({pct:.1f}%)")
    print(f"  │")
    print(f"  ├ 🔗 By Source:")
    for source, count in stats["by_source"].items():
        print(f"      • {source:<32} : {count:>4} jobs")
    print(f"{'=' * 70}\n")

    return db
