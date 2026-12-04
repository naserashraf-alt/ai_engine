"""
=============================================================================
src/api/routes/matching.py - Hybrid Matching & Company Applicant Ranking
=============================================================================
"""

import uuid
from typing import List, Dict, Any
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from starlette.concurrency import run_in_threadpool

from src.schemas import ResumeProfile
from src.api.schemas import (
    DirectJobMatchingRequest,
    DirectJobAcceptedResponse,
    JobSeekerMatchingRequest,
    JobSeekerAcceptedResponse,
    RecommendJobsRequest,
    RankApplicantsRequest,
    RankedApplicantResult,
)
from src.api.security import verify_api_key
from src.api.services import (
    state,
    resolve_candidate_profile,
    evaluate_candidate_sync,
    score_applicants_for_job,
    run_direct_matching_background,
    run_job_seeker_matching_background,
)

router = APIRouter(tags=["Matching Engine"])


@router.post("/match/direct-job", status_code=status.HTTP_201_CREATED, response_model=DirectJobAcceptedResponse, dependencies=[Depends(verify_api_key)])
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


@router.post("/match/job-seeker", status_code=status.HTTP_201_CREATED, response_model=JobSeekerAcceptedResponse, dependencies=[Depends(verify_api_key)])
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


@router.get("/match/results/{job_seeker_id}", dependencies=[Depends(verify_api_key)])
def get_matching_results(job_seeker_id: str):
    """Fetches latest computed matching report for a jobSeekerId without waiting on a webhook."""
    if job_seeker_id in state.matching_results_cache:
        return state.matching_results_cache[job_seeker_id]
    if state.db:
        full = state.db.get_latest_report_by_job_seeker_id(job_seeker_id)
        if full:
            return {
                "jobSeekerId": job_seeker_id,
                "status": "completed",
                "generatedAt": full.get("created_at"),
                "report": full["report"].get("career_agent_report", full["report"])
            }
    raise HTTPException(status_code=404, detail=f"No matching results found yet for jobSeekerId '{job_seeker_id}'")


@router.post("/recommend-jobs", dependencies=[Depends(verify_api_key)])
async def recommend_jobs(request: RecommendJobsRequest):
    """Instant synchronous job recommendation endpoint returning ranked matches with scores and skill gaps."""
    profile = await resolve_candidate_profile(
        job_seeker_id=request.jobSeekerId,
        inline_profile=request.profile
    )
    report = await run_in_threadpool(
        evaluate_candidate_sync,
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


@router.post("/match/rank-applicants", response_model=List[RankedApplicantResult], dependencies=[Depends(verify_api_key)])
def rank_applicants(request: RankApplicantsRequest):
    """Company Flow endpoint: ranks applicants against a job posting with match scores and gap rationale."""
    records: List[Dict[str, Any]] = []
    if request.candidates:
        for idx, p in enumerate(request.candidates, 1):
            records.append({"id": idx, "external_id": p.personal_info.email or str(idx), "profile": p})
    elif state.db:
        all_rows = state.db.get_all_candidate_profiles(limit=200)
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

    return score_applicants_for_job(
        job_title=request.jobTitle,
        job_description=request.jobDescription,
        required_skills=request.requiredSkills,
        experience_level=request.experienceLevel,
        candidate_records=records,
        top_k=request.topK
    )
