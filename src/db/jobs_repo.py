"""
=============================================================================
src/db/jobs_repo.py - Jobs CRUD, FTS5/Symbol Search, Cache & Partition Export
=============================================================================
"""

import os
import re
import json
import sqlite3
import hashlib
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime


class JobsRepositoryMixin:
    """Repository methods managing job records, search, stats, and JSON exports."""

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

            is_remote_raw = job.get("is_remote", False)
            if isinstance(is_remote_raw, str):
                is_remote_val = 1 if is_remote_raw.lower() in ("true", "1", "yes", "remote") else 0
            else:
                is_remote_val = 1 if bool(is_remote_raw) else 0

            work_mode = self._to_str(job.get("work_mode", "On-site"), "On-site")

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
        """Bulk imports jobs inside one transaction using an in-memory skill ID cache."""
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
        """Delete a job by its job_id."""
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

    def get_total_count(self, active_only: bool = True) -> int:
        """Returns total number of active jobs in the database."""
        with self._get_conn() as conn:
            where = "WHERE status = 'active'" if active_only else ""
            row = conn.execute(f"SELECT COUNT(*) as cnt FROM jobs {where}").fetchone()
            return row["cnt"]

    def get_all_jobs(self, limit: Optional[int] = None, active_only: bool = True) -> List[Dict[str, Any]]:
        """Returns all jobs as dicts with skills resolved in 1 bulk query."""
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

    def get_job_by_id(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Returns a single job record by job_id or numeric primary key."""
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (str(job_id),)).fetchone()
            if not row and str(job_id).isdigit():
                row = conn.execute("SELECT * FROM jobs WHERE id = ?", (int(job_id),)).fetchone()
            return self._row_to_dict(conn, row) if row else None

    @classmethod
    def _build_geo_conditions(
        cls,
        country: Optional[str] = None,
        remote_only: bool = False,
        normalized_country: Optional[str] = None,
        table_alias: str = ""
    ) -> Tuple[List[str], List[Any]]:
        """Builds shared SQL geographic & remote conditions safely."""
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
            alnum_parts = re.findall(r'[A-Za-z0-9\u0600-\u06ff]+', tok)
            for part in alnum_parts:
                escaped = part.replace('"', '""')
                safe_tokens.append(f'"{escaped}"')
        return " ".join(safe_tokens)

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
        - Uses column projection (skips large original_description blobs).
        - Eliminates N+1 skill queries via 1 bulk JOIN fetch.
        - Uses in-memory read cache invalidated on local writes or external mtime changes.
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

    def get_stats(self) -> Dict[str, Any]:
        """Returns comprehensive database statistics (for active jobs)."""
        with self._get_conn() as conn:
            total = conn.execute("SELECT COUNT(*) as cnt FROM jobs WHERE status = 'active'").fetchone()["cnt"]
            closed_count = conn.execute("SELECT COUNT(*) as cnt FROM jobs WHERE status != 'active'").fetchone()["cnt"]
            remote = conn.execute("SELECT COUNT(*) as cnt FROM jobs WHERE is_remote = 1 AND status = 'active'").fetchone()["cnt"]
            unique_skills = conn.execute("SELECT COUNT(*) as cnt FROM skills").fetchone()["cnt"]
            unique_companies = conn.execute("SELECT COUNT(DISTINCT company) as cnt FROM jobs WHERE status = 'active'").fetchone()["cnt"]

            country_rows = conn.execute("""
                SELECT normalized_country, COUNT(*) as cnt 
                FROM jobs WHERE status = 'active'
                GROUP BY normalized_country 
                ORDER BY cnt DESC
            """).fetchall()
            by_country = {row["normalized_country"] or "Unknown": row["cnt"] for row in country_rows}

            level_rows = conn.execute("""
                SELECT experience_level, COUNT(*) as cnt 
                FROM jobs WHERE status = 'active'
                GROUP BY experience_level 
                ORDER BY cnt DESC
            """).fetchall()
            by_level = {row["experience_level"]: row["cnt"] for row in level_rows}

            source_rows = conn.execute("""
                SELECT source_api, COUNT(*) as cnt 
                FROM jobs WHERE status = 'active'
                GROUP BY source_api 
                ORDER BY cnt DESC
            """).fetchall()
            by_source = {row["source_api"]: row["cnt"] for row in source_rows}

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

    def export_to_json(self, output_path: str, country: Optional[str] = None, remote_only: bool = False) -> int:
        """Export jobs from the database back to JSON format."""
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
        """Export all country partitions + all_remote + gulf_region to by_country/."""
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

        remote_jobs = self.get_remote_jobs()
        path = os.path.join(base_dir, "jobs_all_remote.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(remote_jobs, f, ensure_ascii=False, indent=2)
        results["jobs_all_remote.json"] = len(remote_jobs)

        saudi_jobs = self.get_jobs_by_country("Saudi_Arabia")
        uae_jobs = self.get_jobs_by_country("UAE")
        gulf_jobs = saudi_jobs + uae_jobs
        path = os.path.join(base_dir, "jobs_gulf_region.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(gulf_jobs, f, ensure_ascii=False, indent=2)
        results["jobs_gulf_region.json"] = len(gulf_jobs)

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

        self.save_partition_summary(summary)
        return results
