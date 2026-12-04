"""
=============================================================================
src/db/candidates_repo.py - Candidates, Reports & Partition Summaries Repo
=============================================================================
"""

import os
import json
import sqlite3
from typing import List, Dict, Any, Optional


class CandidatesRepositoryMixin:
    """Repository methods managing candidates, advisory reports, and summaries."""

    def save_candidate(
        self,
        profile_data: Dict[str, Any],
        source_filename: str = "",
        conn: Optional[sqlite3.Connection] = None,
        external_id: Optional[str] = None
    ) -> int:
        """Saves or updates an extracted candidate profile in the candidates table."""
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

    def get_all_candidates(self) -> List[Dict[str, Any]]:
        """Returns all candidates summary rows."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT id, full_name, headline, email, primary_domain, seniority_level, total_years_experience, source_filename, created_at FROM candidates ORDER BY id DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def save_report(
        self,
        report_data: Dict[str, Any],
        candidate_profile: Optional[Dict[str, Any]] = None,
        source_cv: str = "",
        job_seeker_id: Optional[str] = None
    ) -> int:
        """Saves a CareerAgentReport into reports and report_evaluations tables."""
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

    def import_all_existing_jsons(self, project_root: Optional[str] = None) -> Dict[str, int]:
        """Imports extracted CVs, agent reports, and partition summary into SQLite."""
        if not project_root:
            project_root = os.path.dirname(os.path.dirname(self.db_path))

        counts = {
            "candidates_imported": 0,
            "reports_imported": 0,
            "summaries_imported": 0
        }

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
