"""
=============================================================================
src/api_server.py - FastAPI AI Engine Microservice for Masarak (مسارك)
=============================================================================

Purpose:
- High-performance asynchronous REST microservice on port 8000 for direct
  integration with the Masarak Core Backend (.NET), Web Portal, and Flutter App.
- Core & Advisory Endpoints:
  1.  POST /parse-cv & /parse-cv/upload        : Deep CV extraction + DB persistence
  2.  POST /match/direct-job                    : Real async candidate ranking + webhook
  3.  POST /match/job-seeker                    : Real async job matching + webhook
  4.  GET  /match/results/{job_seeker_id}       : Fetch persisted matching results
  5.  POST /recommend-jobs                      : Instant synchronous job matching
  6.  POST /career-report                       : Full Multi-Agent Career Dossier
  7.  POST /match/rank-applicants               : Company Flow applicant ranking
  8.  POST /evaluate/ats & /evaluate/ats/upload : ATS score + targeted JD keyword match
  9.  POST /verify/github                       : Live GitHub Proof-of-Work verification
  10. POST /outreach/generate                   : Tailored Cover Letter & LinkedIn pitch
  11. POST /export/dossier                      : Downloadable PDF / DOCX / Markdown
  12. GET  /jobs/search & GET /jobs/stats       : FTS5 job search & market telemetry
=============================================================================
"""

import os
import re
import sys
import uuid
import shutil
import tempfile
import ipaddress
from collections import OrderedDict
from urllib.parse import urlparse
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone, timedelta
from contextlib import asynccontextmanager

import httpx
from starlette.concurrency import run_in_threadpool
from fastapi import (
    FastAPI, BackgroundTasks, HTTPException, Header, Depends,
    UploadFile, File, Form, Query, status
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from src.ai_extractor import AIExtractor
from src.matcher import JobMatcher
from src.agent_advisor import CareerAdvisorAgent, OutreachAgent
from src.database import JobsDatabase
from src.webhook_client import MasarakWebhookClient
from src.ats_scorer import ATSCompatibilityScorer, ATSScoreResult
from src.github_verifier import (
    GitHubProofOfWorkVerifier, GitHubVerificationReport, OpenSourceRecommendationsReport
)
from src.interview_coach import MockInterviewCoach, MockInterviewSession, AnswerEvaluationResult
from src.cv_builder import ATSCVBuilder
from src.export_manager import ExportManager
from src.skills_ontology import SkillOntology
from src.schemas import ResumeProfile, CareerAgentReport
from config import DB_PATH


# -----------------------------------------------------------------------------
# Security & CORS Helpers
# -----------------------------------------------------------------------------

async def verify_api_key(x_api_key: Optional[str] = Header(default=None, alias="X-API-Key")):
    """Enforces optional X-API-Key authentication when MASARAK_API_KEY is configured."""
    expected_key = os.getenv("MASARAK_API_KEY", "").strip()
    if expected_key and x_api_key != expected_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header"
        )


# -----------------------------------------------------------------------------
# Request & Response Schemas
# -----------------------------------------------------------------------------

class ParseCvRequest(BaseModel):
    url: str = Field(description="URL or local path to the CV file (PDF or DOCX)")
    jobSeekerId: str = Field(description="UUID of the job seeker in Masarak Backend")


class DirectJobMatchingRequest(BaseModel):
    jobId: str = Field(description="UUID of the newly published direct job")
    jobTitle: Optional[str] = Field(default=None, description="Optional job title if not yet indexed in AI DB")
    jobDescription: Optional[str] = Field(default="", description="Optional job description")
    requiredSkills: List[str] = Field(default_factory=list, description="Optional required technical skills")
    experienceLevel: Optional[str] = Field(default="Junior", description="Target seniority level")
    topK: int = Field(default=10, ge=1, le=50)


class DirectJobAcceptedResponse(BaseModel):
    type: str = "direct"
    status: str = "accepted"
    requestId: Optional[str] = None
    jobId: str
    acceptedAt: str


class JobSeekerMatchingRequest(BaseModel):
    jobSeekerId: str
    requestId: Optional[str] = None
    scrapedLookbackDays: Optional[int] = 30
    topK: int = Field(default=8, ge=1, le=30)
    country: Optional[str] = None
    remoteOnly: bool = False


class JobSeekerAcceptedResponse(BaseModel):
    type: str = "job-seeker"
    status: str = "accepted"
    requestId: str
    jobSeekerId: str
    scrapedLookbackDays: int
    acceptedAt: str


class RecommendJobsRequest(BaseModel):
    jobSeekerId: Optional[str] = Field(default=None, description="Stored candidate UUID from /parse-cv")
    profile: Optional[ResumeProfile] = Field(default=None, description="Optional inline ResumeProfile")
    topK: int = Field(default=8, ge=1, le=30)
    country: Optional[str] = Field(default=None, description="Optional country filter (e.g., Egypt, Saudi Arabia, UAE)")
    remoteOnly: bool = Field(default=False)


class CareerReportRequest(BaseModel):
    jobSeekerId: Optional[str] = Field(default=None, description="Stored candidate UUID from /parse-cv")
    cvPath: Optional[str] = Field(default=None, description="Optional local path or URL to CV file")
    profile: Optional[ResumeProfile] = Field(default=None, description="Optional inline ResumeProfile")
    topK: int = Field(default=5, ge=1, le=20)
    country: Optional[str] = None
    remoteOnly: bool = False


class RankApplicantsRequest(BaseModel):
    jobTitle: str = Field(description="Target job title posted by company")
    jobDescription: str = Field(default="", description="Full job description")
    requiredSkills: List[str] = Field(default_factory=list, description="Explicit required skills")
    experienceLevel: str = Field(default="Junior", description="Target level: Entry-Level / Junior / Mid-Level / Senior / Lead")
    candidateIds: Optional[List[str]] = Field(default=None, description="Optional list of jobSeekerIds to filter DB candidates")
    candidates: Optional[List[ResumeProfile]] = Field(default=None, description="Optional inline list of ResumeProfiles")
    topK: int = Field(default=10, ge=1, le=100)


class RankedApplicantResult(BaseModel):
    rank: int
    candidate_id: str
    candidate_name: str
    headline: str
    primary_domain: str
    seniority_level: str
    years_of_experience: float
    match_score: float
    skills_score: float
    seniority_score: float
    matched_skills: List[str]
    missing_skills: List[str]
    rationale: str


class ATSEvaluateRequest(BaseModel):
    cvPath: str = Field(description="Local path or URL to CV file")
    targetJobDescription: Optional[str] = Field(default=None, description="Optional job description for targeted keyword alignment")


class GitHubVerifyRequest(BaseModel):
    githubUrl: str = Field(description="URL to candidate GitHub profile")
    claimedSkills: List[str] = Field(default_factory=list, description="Skills claimed in resume")


class OutreachGenerateRequest(BaseModel):
    candidateName: str
    jobTitle: str
    company: str
    matchedSkills: List[str] = Field(default_factory=list)
    domain: str = Field(default="Software Engineering")


class ExportDossierRequest(BaseModel):
    report: CareerAgentReport
    profile: Optional[ResumeProfile] = None
    format: str = Field(default="pdf", description="Export format: 'pdf', 'docx', or 'markdown'")


class OpenSourceRecommendRequest(BaseModel):
    jobSeekerId: Optional[str] = None
    skills: List[str] = Field(default_factory=list, description="Candidate technical skills")
    domain: str = Field(default="Software Engineering")
    seniorityLevel: str = Field(default="Junior")
    limit: int = Field(default=6, ge=1, le=12)


class InterviewStartRequest(BaseModel):
    jobSeekerId: Optional[str] = None
    cvPath: Optional[str] = None
    profile: Optional[ResumeProfile] = None
    targetRole: Optional[str] = None
    company: Optional[str] = None
    questionCount: int = Field(default=6, ge=2, le=12)


class InterviewEvaluateRequest(BaseModel):
    questionText: str
    candidateAnswer: str
    targetRole: str = Field(default="Software Engineer")
    expectedKeyPoints: List[str] = Field(default_factory=list)


class BuildOptimizedCvRequest(BaseModel):
    jobSeekerId: Optional[str] = None
    cvPath: Optional[str] = None
    profile: Optional[ResumeProfile] = None
    targetJobDescription: Optional[str] = None
    format: str = Field(default="pdf", description="Output format: 'pdf' or 'docx'")


# -----------------------------------------------------------------------------
# App Lifespan & Global Singletons
# -----------------------------------------------------------------------------

extractor: Optional[AIExtractor] = None
matcher: Optional[JobMatcher] = None
agent: Optional[CareerAdvisorAgent] = None
db: Optional[JobsDatabase] = None
webhook_client: Optional[MasarakWebhookClient] = None
interview_coach: Optional[MockInterviewCoach] = None
matching_results_cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()
MAX_MATCHING_CACHE_ENTRIES = 256
ALLOWED_CV_EXTENSIONS = (".pdf", ".docx", ".doc", ".txt")
MAX_CV_DOWNLOAD_BYTES = 15 * 1024 * 1024


def _store_matching_result(job_seeker_id: str, payload: Dict[str, Any]):
    """Stores matching results in a bounded LRU cache to prevent unbounded memory growth."""
    matching_results_cache[job_seeker_id] = payload
    matching_results_cache.move_to_end(job_seeker_id)
    while len(matching_results_cache) > MAX_MATCHING_CACHE_ENTRIES:
        matching_results_cache.popitem(last=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global extractor, matcher, agent, db, webhook_client, interview_coach
    print("🚀 [FastAPI] Initializing منصة مسارك (Masarak) AI Engine Microservice...")
    extractor = AIExtractor()
    db = JobsDatabase(DB_PATH)
    db.bootstrap_if_empty()
    matcher = JobMatcher()
    matcher._db = db
    matcher._ensure_neural_index()
    db.get_jobs_for_matching()  # Pre-warm projected read cache (< 30ms)
    agent = CareerAdvisorAgent()
    webhook_client = MasarakWebhookClient()
    interview_coach = MockInterviewCoach()
    print("✅ [FastAPI] منصة مسارك AI Engine Microservice is ready on port 8000!")
    yield
    print("🛑 [FastAPI] Shutting down منصة مسارك AI Engine Microservice...")


app = FastAPI(
    title="منصة مسارك (Masarak) AI Engine Microservice",
    description="State-of-the-art AI CV Extraction, ATS Auditing & Hybrid Job Matching API for منصة مسارك (Masarak)",
    version="2.1.0",
    lifespan=lifespan
)

cors_origins = [o.strip() for o in os.getenv("CORS_ALLOW_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# -----------------------------------------------------------------------------
# Shared Domain & File Helpers
# -----------------------------------------------------------------------------

async def _resolve_cv_file(file_path_or_url: str) -> tuple[str, Optional[str]]:
    """
    Safely resolves a local CV path (restricted to allowed project/temp directories)
    or streams a remote HTTP/HTTPS CV URL with scheme/metadata guards and size caps.
    Returns (usable_local_path, temp_file_path_to_cleanup).
    """
    raw = (file_path_or_url or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="CV path or URL cannot be empty.")

    lower = raw.lower()
    if "://" in raw and not (lower.startswith("http://") or lower.startswith("https://")):
        raise HTTPException(status_code=400, detail="Unsupported URI scheme. Only http://, https://, or valid CV files are permitted.")

    if lower.startswith("http://") or lower.startswith("https://"):
        parsed = urlparse(raw)
        hostname = (parsed.hostname or "").strip().lower()
        if not hostname:
            raise HTTPException(status_code=400, detail="Invalid remote CV URL.")
        # Block cloud metadata / link-local endpoints (SSRF protection)
        try:
            ip_obj = ipaddress.ip_address(hostname)
            if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
                raise HTTPException(status_code=403, detail="Access to link-local or metadata endpoints is forbidden.")
        except ValueError:
            if hostname in ("metadata.google.internal", "metadata"):
                raise HTTPException(status_code=403, detail="Access to metadata endpoints is forbidden.")

        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                async with client.stream("GET", raw) as resp:
                    if resp.status_code != 200:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Failed to fetch CV file from URL (HTTP {resp.status_code})"
                        )
                    suffix = ".docx" if ".docx" in lower else (".doc" if ".doc" in lower else ".pdf")
                    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                    total_bytes = 0
                    try:
                        async for chunk in resp.aiter_bytes(65536):
                            total_bytes += len(chunk)
                            if total_bytes > MAX_CV_DOWNLOAD_BYTES:
                                temp_file.close()
                                _cleanup_temp(temp_file.name)
                                raise HTTPException(status_code=413, detail="Remote CV file exceeds 15 MB limit.")
                            temp_file.write(chunk)
                        temp_file.close()
                        return temp_file.name, temp_file.name
                    except HTTPException:
                        raise
                    except Exception:
                        temp_file.close()
                        _cleanup_temp(temp_file.name)
                        raise
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Error downloading CV file: {e}")

    # Local file path: enforce allowed extension & directory sandbox against Path Traversal
    real_path = os.path.realpath(raw)
    ext = os.path.splitext(real_path)[1].lower()
    if ext not in ALLOWED_CV_EXTENSIONS:
        raise HTTPException(
            status_code=403,
            detail=f"Forbidden local CV file type '{ext}'. Allowed: {', '.join(ALLOWED_CV_EXTENSIONS)}"
        )

    if os.getenv("ALLOW_ARBITRARY_LOCAL_CV_PATHS", "").strip().lower() not in ("1", "true", "yes"):
        allowed_roots = [
            os.path.realpath(os.path.join(BASE_DIR, "data", "sample_cvs")),
            os.path.realpath(os.path.join(BASE_DIR, "data", "uploads")),
            os.path.realpath(tempfile.gettempdir()),
        ]
        in_allowed_root = False
        for root in allowed_roots:
            try:
                if os.path.commonpath([real_path, root]) == root:
                    in_allowed_root = True
                    break
            except ValueError:
                continue
        if not in_allowed_root:
            raise HTTPException(
                status_code=403,
                detail="Access denied: local CV path is outside allowed CV directories."
            )

    if not os.path.isfile(real_path):
        raise HTTPException(status_code=404, detail=f"CV file not found: {raw}")
    return real_path, None


def _cleanup_temp(path: Optional[str]):
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except Exception:
            pass


async def _resolve_candidate_profile(
    job_seeker_id: Optional[str] = None,
    cv_path: Optional[str] = None,
    inline_profile: Optional[ResumeProfile] = None
) -> ResumeProfile:
    """Resolves a ResumeProfile from inline payload, DB storage, or a CV file."""
    if inline_profile is not None:
        return inline_profile

    if job_seeker_id and db:
        row = db.get_candidate_by_external_id(job_seeker_id)
        if row and row.get("profile"):
            return ResumeProfile.model_validate(row["profile"])

    if cv_path:
        resolved_path, temp_file = await _resolve_cv_file(cv_path)
        try:
            return await run_in_threadpool(extractor.extract_from_file, resolved_path)
        finally:
            _cleanup_temp(temp_file)

    raise HTTPException(
        status_code=404,
        detail="Candidate profile not found. Provide 'profile', valid 'cvPath', or parse a CV first via /parse-cv."
    )


def _evaluate_candidate_sync(
    profile: ResumeProfile,
    top_k: int = 8,
    country: Optional[str] = None,
    remote_only: bool = False,
    job_seeker_id: Optional[str] = None
) -> CareerAgentReport:
    """Runs real Hybrid Retrieval + Multi-Agent Evaluation and persists the report."""
    candidates = matcher.retrieve_candidates(profile, top_k=top_k, country=country, remote_only=remote_only)
    report = agent.evaluate_and_advise(profile, candidates, top_n=top_k)
    if db:
        try:
            db.save_report(
                report.model_dump(),
                candidate_profile=profile.model_dump(),
                source_cv=job_seeker_id or profile.personal_info.full_name,
                job_seeker_id=job_seeker_id
            )
        except Exception as e:
            print(f"⚠️ [DB Save Notice]: Could not persist report: {e}")
    return report


def _score_applicants_for_job(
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


# -----------------------------------------------------------------------------
# Background Worker Tasks (Real Matching + DB Persistence)
# -----------------------------------------------------------------------------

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
        db_job = db.get_job_by_id(job_id) if db else None
        effective_title = job_title or (db_job.get("title") if db_job else "Software Engineer")
        effective_desc = job_description or (db_job.get("cleaned_description") if db_job else "")
        effective_skills = required_skills or (db_job.get("required_skills") if db_job else []) or []
        effective_level = experience_level or (db_job.get("experience_level") if db_job else "Junior")

        raw_candidates = db.get_all_candidate_profiles(limit=200) if db else []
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
            _score_applicants_for_job,
            job_title=effective_title,
            job_description=effective_desc,
            required_skills=effective_skills,
            experience_level=effective_level,
            candidate_records=records,
            top_k=top_k
        )
        matches_payload = [r.model_dump() for r in ranked]

        await webhook_client.send_direct_completed(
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
        await webhook_client.send_direct_failed(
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
        total_jobs = db.get_total_count() if db else 0
        stored = db.get_candidate_by_external_id(job_seeker_id) if db else None

        matches_payload: List[Dict[str, Any]] = []
        if stored and stored.get("profile"):
            profile = ResumeProfile.model_validate(stored["profile"])
            report = await run_in_threadpool(
                _evaluate_candidate_sync,
                profile=profile,
                top_k=top_k,
                country=country,
                remote_only=remote_only,
                job_seeker_id=job_seeker_id
            )
            matches_payload = [ev.model_dump() for ev in report.job_evaluations]
            _store_matching_result(job_seeker_id, {
                "jobSeekerId": job_seeker_id,
                "requestId": request_id,
                "status": "completed",
                "generatedAt": datetime.now(timezone.utc).isoformat(),
                "report": report.model_dump()
            })

        now = datetime.now(timezone.utc)
        since = now - timedelta(days=max(1, lookback_days))
        await webhook_client.send_scraped_completed(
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


# -----------------------------------------------------------------------------
# API Endpoints
# -----------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def root():
    """Redirect root traffic directly to interactive Swagger API docs."""
    return RedirectResponse(url="/docs")


@app.get("/health", status_code=status.HTTP_200_OK)
def health_check():
    """Health check endpoint for Docker container and orchestrators."""
    total_jobs = db.get_total_count() if db else 0
    return {
        "status": "healthy",
        "service": "masarak_ai_engine",
        "platform": "منصة مسارك (Masarak)",
        "version": "2.1.0",
        "indexed_jobs_count": total_jobs,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


@app.post("/parse-cv", status_code=status.HTTP_200_OK, dependencies=[Depends(verify_api_key)])
async def parse_cv(request: ParseCvRequest):
    """
    Parses a CV from a URL or local path, persists the candidate profile in jobs.db,
    and returns the structured backend contract JSON.
    """
    file_path, temp_file = await _resolve_cv_file(request.url)
    try:
        profile = await run_in_threadpool(extractor.extract_from_file, file_path)
        if db:
            db.save_candidate(profile.model_dump(), source_filename=request.url, external_id=request.jobSeekerId)
        return profile.to_masarak_dict(request.jobSeekerId)
    finally:
        _cleanup_temp(temp_file)


@app.post("/parse-cv/upload", status_code=status.HTTP_200_OK, dependencies=[Depends(verify_api_key)])
async def parse_cv_upload(
    file: UploadFile = File(..., description="PDF or DOCX resume file"),
    jobSeekerId: str = Form(..., description="UUID of the job seeker in Masarak Backend")
):
    """Direct multipart file-upload endpoint for remote .NET / Flutter / Web clients."""
    suffix = os.path.splitext(file.filename or "resume.pdf")[1].lower()
    if suffix not in ALLOWED_CV_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file format '{suffix}'. Upload PDF or DOCX.")

    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        shutil.copyfileobj(file.file, temp_file)
        temp_file.close()
        profile = await run_in_threadpool(extractor.extract_from_file, temp_file.name)
        if db:
            db.save_candidate(profile.model_dump(), source_filename=file.filename or "", external_id=jobSeekerId)
        return profile.to_masarak_dict(jobSeekerId)
    finally:
        _cleanup_temp(temp_file.name)


@app.post("/match/direct-job", status_code=status.HTTP_201_CREATED, response_model=DirectJobAcceptedResponse, dependencies=[Depends(verify_api_key)])
def match_direct_job(request: DirectJobMatchingRequest, background_tasks: BackgroundTasks):
    """Triggered when a company publishes a new job; ranks registered candidates asynchronously."""
    started_at = datetime.now(timezone.utc)
    req_id = f"matcher-direct-{uuid.uuid4().hex[:8]}"

    background_tasks.add_task(
        run_direct_matching_background,
        job_id=request.jobId,
        request_id=req_id,
        started_at=started_at,
        job_title=request.jobTitle,
        job_description=request.jobDescription or "",
        required_skills=request.requiredSkills,
        experience_level=request.experienceLevel or "Junior",
        top_k=request.topK
    )

    return DirectJobAcceptedResponse(
        type="direct",
        status="accepted",
        requestId=req_id,
        jobId=request.jobId,
        acceptedAt=started_at.isoformat()
    )


@app.post("/match/job-seeker", status_code=status.HTTP_201_CREATED, response_model=JobSeekerAcceptedResponse, dependencies=[Depends(verify_api_key)])
def match_job_seeker(request: JobSeekerMatchingRequest, background_tasks: BackgroundTasks):
    """Triggered when a job seeker updates their profile; runs real matching asynchronously."""
    started_at = datetime.now(timezone.utc)
    req_id = request.requestId or f"matcher-seeker-{uuid.uuid4().hex[:8]}"
    days = request.scrapedLookbackDays or 30

    background_tasks.add_task(
        run_job_seeker_matching_background,
        job_seeker_id=request.jobSeekerId,
        request_id=req_id,
        started_at=started_at,
        lookback_days=days,
        top_k=request.topK,
        country=request.country,
        remote_only=request.remoteOnly
    )

    return JobSeekerAcceptedResponse(
        type="job-seeker",
        status="accepted",
        requestId=req_id,
        jobSeekerId=request.jobSeekerId,
        scrapedLookbackDays=days,
        acceptedAt=started_at.isoformat()
    )


@app.get("/match/results/{job_seeker_id}", dependencies=[Depends(verify_api_key)])
def get_matching_results(job_seeker_id: str):
    """Fetches latest computed matching report for a jobSeekerId without waiting on a webhook."""
    if job_seeker_id in matching_results_cache:
        return matching_results_cache[job_seeker_id]
    if db:
        full = db.get_latest_report_by_job_seeker_id(job_seeker_id)
        if full:
            return {
                "jobSeekerId": job_seeker_id,
                "status": "completed",
                "generatedAt": full.get("created_at"),
                "report": full["report"].get("career_agent_report", full["report"])
            }
    raise HTTPException(status_code=404, detail=f"No matching results found yet for jobSeekerId '{job_seeker_id}'")


@app.post("/recommend-jobs", dependencies=[Depends(verify_api_key)])
async def recommend_jobs(request: RecommendJobsRequest):
    """Instant synchronous job recommendation endpoint returning ranked matches with scores and skill gaps."""
    profile = await _resolve_candidate_profile(
        job_seeker_id=request.jobSeekerId,
        inline_profile=request.profile
    )
    report = await run_in_threadpool(
        _evaluate_candidate_sync,
        profile=profile,
        top_k=request.topK,
        country=request.country,
        remote_only=request.remoteOnly,
        job_seeker_id=request.jobSeekerId
    )
    return {
        "candidateName": report.candidate_name,
        "targetDomain": report.target_domain,
        "seniorityAssessment": report.seniority_assessment,
        "totalMatched": len(report.job_evaluations),
        "recommendations": [ev.model_dump() for ev in report.job_evaluations]
    }


@app.post("/career-report", response_model=CareerAgentReport, dependencies=[Depends(verify_api_key)])
async def generate_career_report(request: CareerReportRequest):
    """Returns full Multi-Agent Career Dossier (bilingual summaries, matched jobs, Google XYZ makeovers, 12-week roadmap)."""
    profile = await _resolve_candidate_profile(
        job_seeker_id=request.jobSeekerId,
        cv_path=request.cvPath,
        inline_profile=request.profile
    )
    return await run_in_threadpool(
        _evaluate_candidate_sync,
        profile=profile,
        top_k=request.topK,
        country=request.country,
        remote_only=request.remoteOnly,
        job_seeker_id=request.jobSeekerId
    )


@app.post("/match/rank-applicants", response_model=List[RankedApplicantResult], dependencies=[Depends(verify_api_key)])
def rank_applicants(request: RankApplicantsRequest):
    """Company Flow endpoint: ranks applicants against a job posting with match scores and gap rationale."""
    records: List[Dict[str, Any]] = []
    if request.candidates:
        for idx, p in enumerate(request.candidates, 1):
            records.append({"id": idx, "external_id": p.personal_info.email or str(idx), "profile": p})
    elif db:
        all_rows = db.get_all_candidate_profiles(limit=200)
        allowed = set(request.candidateIds) if request.candidateIds else None
        for row in all_rows:
            ext_id = str(row.get("external_id") or row.get("id"))
            if allowed and ext_id not in allowed:
                continue
            if row.get("profile"):
                try:
                    records.append({
                        "id": row["id"],
                        "external_id": ext_id,
                        "profile": ResumeProfile.model_validate(row["profile"])
                    })
                except Exception:
                    continue

    if not records:
        return []

    return _score_applicants_for_job(
        job_title=request.jobTitle,
        job_description=request.jobDescription,
        required_skills=request.requiredSkills,
        experience_level=request.experienceLevel,
        candidate_records=records,
        top_k=request.topK
    )


@app.post("/evaluate/ats", response_model=ATSScoreResult, dependencies=[Depends(verify_api_key)])
async def evaluate_ats(request: ATSEvaluateRequest):
    """Evaluates a CV file (local or HTTP URL) against enterprise ATS criteria and optional target JD."""
    file_path, temp_file = await _resolve_cv_file(request.cvPath)
    try:
        profile = await run_in_threadpool(extractor.extract_from_file, file_path)
        return await run_in_threadpool(ATSCompatibilityScorer.evaluate, profile, target_job_description=request.targetJobDescription)
    finally:
        _cleanup_temp(temp_file)


@app.post("/evaluate/ats/upload", response_model=ATSScoreResult, dependencies=[Depends(verify_api_key)])
async def evaluate_ats_upload(
    file: UploadFile = File(..., description="PDF or DOCX resume file"),
    targetJobDescription: Optional[str] = Form(default=None, description="Optional job description for keyword matching")
):
    """Direct file-upload ATS evaluation endpoint for remote .NET / Flutter / Web clients."""
    suffix = os.path.splitext(file.filename or "resume.pdf")[1].lower()
    if suffix not in ALLOWED_CV_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file format '{suffix}'.")

    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        shutil.copyfileobj(file.file, temp_file)
        temp_file.close()
        profile = await run_in_threadpool(extractor.extract_from_file, temp_file.name)
        return await run_in_threadpool(ATSCompatibilityScorer.evaluate, profile, target_job_description=targetJobDescription)
    finally:
        _cleanup_temp(temp_file.name)


@app.post("/verify/github", response_model=GitHubVerificationReport, dependencies=[Depends(verify_api_key)])
async def verify_github(request: GitHubVerifyRequest):
    """Inspects candidate's live public GitHub profile and verifies code repositories against claimed skills."""
    return await GitHubProofOfWorkVerifier.verify_candidate(
        github_url=request.githubUrl,
        claimed_skills=request.claimedSkills
    )


@app.post("/outreach/generate", dependencies=[Depends(verify_api_key)])
def generate_outreach(request: OutreachGenerateRequest):
    """Generates a tailored Cover Letter and LinkedIn InMail pitch for a specific target role and company."""
    return {
        "coverLetter": OutreachAgent.generate_cover_letter(
            candidate_name=request.candidateName,
            job_title=request.jobTitle,
            company=request.company,
            matched_skills=request.matchedSkills,
            domain=request.domain
        ),
        "linkedinPitch": OutreachAgent.generate_linkedin_pitch(
            candidate_name=request.candidateName,
            job_title=request.jobTitle,
            company=request.company,
            matched_skills=request.matchedSkills
        )
    }


@app.post("/export/dossier", dependencies=[Depends(verify_api_key)])
def export_dossier(request: ExportDossierRequest):
    """Exports a CareerAgentReport into downloadable PDF, DOCX, or Markdown format."""
    fmt = request.format.strip().lower()
    safe_name = re.sub(r'[^a-zA-Z0-9_-]', '_', request.report.candidate_name or "Masarak_Candidate")

    if fmt == "pdf":
        data_bytes = ExportManager.to_pdf(request.report, profile=request.profile)
        return Response(
            content=data_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_Masarak_Dossier.pdf"'}
        )
    if fmt == "docx":
        data_bytes = ExportManager.to_docx(request.report, profile=request.profile)
        return Response(
            content=data_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_Masarak_Dossier.docx"'}
        )
    if fmt in ("md", "markdown"):
        md_text = ExportManager.to_markdown(request.report, profile=request.profile)
        return Response(
            content=md_text.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_Masarak_Dossier.md"'}
        )

    raise HTTPException(status_code=400, detail="Unsupported format. Choose 'pdf', 'docx', or 'markdown'.")


@app.get("/jobs/search", dependencies=[Depends(verify_api_key)])
def search_jobs(
    q: Optional[str] = Query(default=None, description="Full-text FTS5 query (e.g., 'Flutter', 'Data Engineer', '.NET')"),
    country: Optional[str] = Query(default=None, description="Filter by country (e.g., 'Egypt', 'Saudi Arabia', 'UAE')"),
    remoteOnly: bool = Query(default=False, description="Only return remote roles"),
    limit: int = Query(default=20, ge=1, le=100)
):
    """Fast FTS5 & geographic search across active vetted job postings."""
    if not db:
        return {"total": 0, "jobs": []}
    if q and q.strip():
        results = db.search_jobs(q.strip(), limit=limit, country=country, remote_only=remoteOnly)
    else:
        results = db.get_jobs_for_matching(country=country, remote_only=remoteOnly)[:limit]
    return {"total": len(results), "jobs": results}


@app.get("/jobs/stats", dependencies=[Depends(verify_api_key)])
def get_jobs_stats():
    """Returns market statistics (total active jobs, top skills, country distribution)."""
    if not db:
        return {"total_jobs": 0}
    return db.get_stats()


@app.get("/jobs/changes", dependencies=[Depends(verify_api_key)])
def get_jobs_changes(
    since: str = Query(..., description="ISO timestamp cutoff for incremental sync (e.g. '2026-12-01 00:00:00')"),
    limit: int = Query(default=200, ge=1, le=1000)
):
    """Incremental CDC sync endpoint returning active/closed jobs updated since `since` for .NET SQL Server."""
    if not db:
        return {"total": 0, "changes": []}
    changes = db.get_changed_jobs_since(since_iso=since, limit=limit)
    return {"since": since, "total": len(changes), "changes": changes}


@app.post("/github/open-source-recommendations", response_model=OpenSourceRecommendationsReport, dependencies=[Depends(verify_api_key)])
async def recommend_open_source(request: OpenSourceRecommendRequest):
    """Recommends active GitHub open-source repositories and starter-friendly 'good first issues'."""
    skills = list(request.skills)
    domain = request.domain
    seniority = request.seniorityLevel

    if request.jobSeekerId and not skills and db:
        stored = db.get_candidate_by_external_id(request.jobSeekerId)
        if stored and stored.get("profile"):
            prof = ResumeProfile.model_validate(stored["profile"])
            skills = prof.normalized_skills_flat
            domain = prof.primary_domain
            seniority = prof.seniority_level

    return await GitHubProofOfWorkVerifier.recommend_open_source_projects(
        skills=skills,
        domain=domain,
        seniority_level=seniority,
        limit=request.limit
    )


@app.post("/interview/start", response_model=MockInterviewSession, dependencies=[Depends(verify_api_key)])
async def start_mock_interview(request: InterviewStartRequest):
    """Starts an AI mock interview anchored in the candidate's real CV projects and target role."""
    profile = await _resolve_candidate_profile(
        job_seeker_id=request.jobSeekerId,
        cv_path=request.cvPath,
        inline_profile=request.profile
    )
    coach = interview_coach or MockInterviewCoach()
    return await run_in_threadpool(
        coach.start_interview,
        profile=profile,
        target_role=request.targetRole,
        company=request.company,
        question_count=request.questionCount
    )


@app.post("/interview/evaluate-answer", response_model=AnswerEvaluationResult, dependencies=[Depends(verify_api_key)])
def evaluate_interview_answer(request: InterviewEvaluateRequest):
    """Evaluates a candidate's mock interview response with score (0-10) and model answer tips."""
    coach = interview_coach or MockInterviewCoach()
    return coach.evaluate_answer(
        question_text=request.questionText,
        candidate_answer=request.candidateAnswer,
        target_role=request.targetRole,
        expected_key_points=request.expectedKeyPoints
    )


@app.post("/cv/build-optimized", dependencies=[Depends(verify_api_key)])
async def build_optimized_cv(request: BuildOptimizedCvRequest):
    """Builds and downloads an ATS-compliant optimized CV (PDF or DOCX) applying Google XYZ makeovers."""
    profile = await _resolve_candidate_profile(
        job_seeker_id=request.jobSeekerId,
        cv_path=request.cvPath,
        inline_profile=request.profile
    )
    safe_name = re.sub(r'[^a-zA-Z0-9_-]', '_', profile.personal_info.full_name or "Masarak_Resume")
    fmt = request.format.strip().lower()

    if fmt == "docx":
        data_bytes = await run_in_threadpool(
            ATSCVBuilder.build_docx,
            profile,
            target_job_description=request.targetJobDescription
        )
        return Response(
            content=data_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_ATS_Optimized.docx"'}
        )

    data_bytes = await run_in_threadpool(
        ATSCVBuilder.build_pdf,
        profile,
        target_job_description=request.targetJobDescription
    )
    return Response(
        content=data_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}_ATS_Optimized.pdf"'}
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.api_server:app", host="0.0.0.0", port=8000, reload=True)
