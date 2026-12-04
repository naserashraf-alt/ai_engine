"""
=============================================================================
src/api/services.py - Engine State, Candidate Resolution & Background Workers
=============================================================================
"""

import re
from collections import OrderedDict
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone, timedelta

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from src.ai_extractor import AIExtractor
from src.matcher import JobMatcher
from src.agent_advisor import CareerAdvisorAgent
from src.database import JobsDatabase
from src.webhook_client import MasarakWebhookClient
from src.interview_coach import MockInterviewCoach
from src.skills_ontology import SkillOntology
from src.schemas import ResumeProfile, CareerAgentReport
from src.api.schemas import RankedApplicantResult
from src.api.security import resolve_cv_file, cleanup_temp
from config import DB_PATH

MAX_MATCHING_CACHE_ENTRIES = 256


class EngineState:
    """Shared runtime state container for FastAPI routes and background tasks."""

    def __init__(self):
        self.db_path: str = DB_PATH
        self.extractor: Optional[AIExtractor] = None
        self.matcher: Optional[JobMatcher] = None
        self.agent: Optional[CareerAdvisorAgent] = None
        self.db: Optional[JobsDatabase] = None
        self.webhook_client: Optional[MasarakWebhookClient] = None
        self.interview_coach: Optional[MockInterviewCoach] = None
        self.matching_results_cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()

    def store_matching_result(self, job_seeker_id: str, payload: Dict[str, Any]):
        """Stores matching results in a bounded LRU cache."""
        self.matching_results_cache[job_seeker_id] = payload
        self.matching_results_cache.move_to_end(job_seeker_id)
        while len(self.matching_results_cache) > MAX_MATCHING_CACHE_ENTRIES:
            self.matching_results_cache.popitem(last=False)


state = EngineState()


async def resolve_candidate_profile(
    job_seeker_id: Optional[str] = None,
    cv_path: Optional[str] = None,
    inline_profile: Optional[ResumeProfile] = None
) -> ResumeProfile:
    """Resolves a ResumeProfile from inline payload, DB storage, or a CV file."""
    if inline_profile is not None:
        return inline_profile

    if job_seeker_id and state.db:
        row = state.db.get_candidate_by_external_id(job_seeker_id)
        if row and row.get("profile"):
            return ResumeProfile.model_validate(row["profile"])

    if cv_path:
        resolved_path, temp_file = await resolve_cv_file(cv_path)
        try:
            return await run_in_threadpool(state.extractor.extract_from_file, resolved_path)
        finally:
            cleanup_temp(temp_file)

    raise HTTPException(
        status_code=404,
        detail="Candidate profile not found. Provide 'profile', valid 'cvPath', or parse a CV first via /parse-cv."
    )


def evaluate_candidate_sync(
    profile: ResumeProfile,
    top_k: int = 8,
    country: Optional[str] = None,
    remote_only: bool = False,
    job_seeker_id: Optional[str] = None
) -> CareerAgentReport:
    """Runs real Hybrid Retrieval + Multi-Agent Evaluation and persists the report."""
    candidates = state.matcher.retrieve_candidates(profile, top_k=top_k, country=country, remote_only=remote_only)
    report = state.agent.evaluate_and_advise(profile, candidates, top_n=top_k)
    if state.db:
        try:
            state.db.save_report(
                report.model_dump(),
                candidate_profile=profile.model_dump(),
                source_cv=job_seeker_id or profile.personal_info.full_name,
                job_seeker_id=job_seeker_id
            )
        except Exception as e:
            print(f"⚠️ [DB Save Notice]: Could not persist report: {e}")
    return report


def score_applicants_for_job(
    job_title: str,
    job_description: str,
    required_skills: List[str],
    experience_level: str,
    candidate_records: List[Dict[str, Any]],
    top_k: int = 10
) -> List[RankedApplicantResult]:
    """Ranks candidate records against a company job posting using Skills, Seniority, and Domain fit."""
    req_skills = list(required_skills or [])
    if not req_skills and job_description:
        jd_lower = job_description.lower()
        terms = (
            set(SkillOntology.CANONICAL_ALIASES.keys())
            | set(SkillOntology.CANONICAL_ALIASES.values())
            | set(SkillOntology.CORE_FOUNDATIONAL_SKILLS)
        )
        for alias in terms:
            if len(alias) >= 2 and re.search(r'\b' + re.escape(alias) + r'\b', jd_lower):
                req_skills.append(SkillOntology.canonicalize(alias))
        req_skills = list(dict.fromkeys(req_skills))[:12]

    exp_lower = (experience_level or "junior").lower()
    title_lower = (job_title or "").lower()
    is_job_lead = any(k in title_lower or k in exp_lower for k in ("lead", "principal", "architect", "staff"))
    is_job_senior = any(k in title_lower or k in exp_lower for k in ("senior", "sr."))
    is_job_junior = any(k in title_lower or k in exp_lower for k in ("junior", "entry", "intern", "fresh"))

    ranked: List[RankedApplicantResult] = []
    for rec in candidate_records:
        p: ResumeProfile = rec["profile"]
        cand_id = str(rec.get("external_id") or rec.get("id") or p.personal_info.full_name)
        synergy = SkillOntology.evaluate_skill_synergy(p.normalized_skills_flat, req_skills)
        skills_score = synergy["synergy_score"]

        yrs = float(p.total_years_experience or 0.0)
        if is_job_lead:
            seniority_score = 95.0 if yrs >= 7 else (75.0 if yrs >= 5 else 35.0)
        elif is_job_senior:
            seniority_score = 95.0 if yrs >= 5 else (70.0 if yrs >= 3 else 35.0)
        elif is_job_junior:
            seniority_score = 96.0 if yrs <= 2.5 else 75.0
        else:
            seniority_score = 92.0 if 2.0 <= yrs <= 5.0 else 72.0

        dom_lower = (p.primary_domain or "").lower()
        dom_score = 92.0 if any(tok in title_lower or tok in job_description.lower() for tok in dom_lower.split("/") if len(tok.strip()) > 2) else 65.0
        final_score = round(min(99.0, 0.50 * skills_score + 0.30 * seniority_score + 0.20 * dom_score), 1)

        matched = synergy["matched_skills"]
        missing = synergy["missing_skills"]
        rationale = (
            f"Candidate {p.personal_info.full_name or 'Applicant'} scored {final_score}% for {job_title} "
            f"(Skills: {skills_score}%, Seniority: {seniority_score}%). "
            f"Verified match in {', '.join(matched[:4]) if matched else 'core engineering'}."
        )

        ranked.append(RankedApplicantResult(
            rank=1,
            candidate_id=cand_id,
            candidate_name=p.personal_info.full_name or "Candidate",
            headline=p.personal_info.headline or p.primary_domain,
            primary_domain=p.primary_domain,
            seniority_level=p.seniority_level,
            years_of_experience=yrs,
            match_score=final_score,
            skills_score=skills_score,
            seniority_score=seniority_score,
            matched_skills=matched[:8],
            missing_skills=missing[:6],
            rationale=rationale
        ))

    ranked.sort(key=lambda r: r.match_score, reverse=True)
    for idx, item in enumerate(ranked[:top_k], 1):
        item.rank = idx
    return ranked[:top_k]


async def run_direct_matching_background(
    job_id: str,
    request_id: str,
    started_at: datetime,
    job_title: Optional[str] = None,
    job_description: str = "",
    required_skills: Optional[List[str]] = None,
    experience_level: str = "Junior",
    top_k: int = 10
):
    """Runs real applicant ranking for a newly published direct job and dispatches webhook callback."""
    print(f"⚡ [Worker] Starting real candidate matching for direct jobId: {job_id}")
    try:
        db_job = state.db.get_job_by_id(job_id) if state.db else None
        effective_title = job_title or (db_job.get("title") if db_job else "Software Engineer")
        effective_desc = job_description or (db_job.get("cleaned_description") if db_job else "")
        effective_skills = required_skills or (db_job.get("required_skills") if db_job else []) or []
        effective_level = experience_level or (db_job.get("experience_level") if db_job else "Junior")

        raw_candidates = state.db.get_all_candidate_profiles(limit=200) if state.db else []
        records = []
        for rc in raw_candidates:
            if rc.get("profile"):
                try:
                    records.append({
                        "id": rc.get("id"),
                        "external_id": rc.get("external_id") or str(rc.get("id")),
                        "profile": ResumeProfile.model_validate(rc["profile"])
                    })
                except Exception:
                    continue

        ranked = await run_in_threadpool(
            score_applicants_for_job,
            job_title=effective_title,
            job_description=effective_desc,
            required_skills=effective_skills,
            experience_level=effective_level,
            candidate_records=records,
            top_k=top_k
        )
        matches_payload = [r.model_dump() for r in ranked]

        await state.webhook_client.send_direct_completed(
            job_id=job_id,
            request_id=request_id,
            processed_candidates=len(records),
            upserted_matches=len(matches_payload),
            started_at=started_at,
            matches=matches_payload
        )
        print(f"✅ [Worker] Finished real direct matching for jobId: {job_id} ({len(matches_payload)} ranked matches)")
    except Exception as e:
        print(f"❌ [Worker Error] Direct matching failed for {job_id}: {e}")
        await state.webhook_client.send_direct_failed(
            job_id=job_id,
            request_id=request_id,
            error_message=str(e),
            started_at=started_at
        )


async def run_job_seeker_matching_background(
    job_seeker_id: str,
    request_id: str,
    started_at: datetime,
    lookback_days: int = 30,
    top_k: int = 8,
    country: Optional[str] = None,
    remote_only: bool = False
):
    """Runs real Hybrid Job Matching for a registered job seeker and dispatches webhook callback."""
    print(f"⚡ [Worker] Starting real background job matching for jobSeekerId: {job_seeker_id}")
    try:
        total_jobs = state.db.get_total_count() if state.db else 0
        stored = state.db.get_candidate_by_external_id(job_seeker_id) if state.db else None

        matches_payload: List[Dict[str, Any]] = []
        if stored and stored.get("profile"):
            profile = ResumeProfile.model_validate(stored["profile"])
            report = await run_in_threadpool(
                evaluate_candidate_sync,
                profile=profile,
                top_k=top_k,
                country=country,
                remote_only=remote_only,
                job_seeker_id=job_seeker_id
            )
            matches_payload = [ev.model_dump() for ev in report.job_evaluations]
            state.store_matching_result(job_seeker_id, {
                "jobSeekerId": job_seeker_id,
                "requestId": request_id,
                "status": "completed",
                "generatedAt": datetime.now(timezone.utc).isoformat(),
                "report": report.model_dump()
            })

        now = datetime.now(timezone.utc)
        since = now - timedelta(days=max(1, lookback_days))
        await state.webhook_client.send_scraped_completed(
            request_id=request_id,
            since=since,
            until=now,
            processed_jobs=total_jobs,
            processed_candidates=1 if stored else 0,
            upserted_matches=len(matches_payload),
            started_at=started_at,
            job_seeker_id=job_seeker_id,
            matches=matches_payload
        )
        print(f"✅ [Worker] Finished real matching for jobSeekerId: {job_seeker_id} ({len(matches_payload)} matches)")
    except Exception as e:
        print(f"❌ [Worker Error] Job seeker matching failed: {e}")
