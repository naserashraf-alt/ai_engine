"""
=============================================================================
src/api/routes/career.py - Career Dossier, GitHub, Outreach & Interview Coach
=============================================================================
"""

import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from src.agent_advisor import OutreachAgent
from src.github_verifier import (
    GitHubProofOfWorkVerifier,
    GitHubVerificationReport,
    OpenSourceRecommendationsReport,
)
from src.interview_coach import MockInterviewCoach, MockInterviewSession, AnswerEvaluationResult
from src.export_manager import ExportManager
from src.schemas import ResumeProfile, CareerAgentReport
from src.api.schemas import (
    CareerReportRequest,
    GitHubVerifyRequest,
    OutreachGenerateRequest,
    ExportDossierRequest,
    OpenSourceRecommendRequest,
    InterviewStartRequest,
    InterviewEvaluateRequest,
)
from src.api.security import verify_api_key
from src.api.services import state, resolve_candidate_profile, evaluate_candidate_sync

router = APIRouter(tags=["Career Advisory & Interview"])


@router.post("/career-report", response_model=CareerAgentReport, dependencies=[Depends(verify_api_key)])
async def generate_career_report(request: CareerReportRequest):
    """Returns full Multi-Agent Career Dossier (bilingual summaries, matched jobs, Google XYZ makeovers, 12-week roadmap)."""
    profile = await resolve_candidate_profile(
        job_seeker_id=request.jobSeekerId,
        cv_path=request.cvPath,
        inline_profile=request.profile
    )
    return await run_in_threadpool(
        evaluate_candidate_sync,
        profile=profile,
        top_k=request.topK,
        country=request.country,
        remote_only=request.remoteOnly,
        job_seeker_id=request.jobSeekerId
    )


@router.post("/verify/github", response_model=GitHubVerificationReport, dependencies=[Depends(verify_api_key)])
async def verify_github(request: GitHubVerifyRequest):
    """Inspects candidate's live public GitHub profile and verifies repositories against claimed skills."""
    return await GitHubProofOfWorkVerifier.verify_candidate(
        github_url=request.githubUrl,
        claimed_skills=request.claimedSkills
    )


@router.post("/outreach/generate", dependencies=[Depends(verify_api_key)])
def generate_outreach(request: OutreachGenerateRequest):
    """Generates a tailored Cover Letter and LinkedIn InMail pitch for a target role and company."""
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


@router.post("/export/dossier", dependencies=[Depends(verify_api_key)])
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


@router.post("/github/open-source-recommendations", response_model=OpenSourceRecommendationsReport, dependencies=[Depends(verify_api_key)])
async def recommend_open_source(request: OpenSourceRecommendRequest):
    """Recommends active GitHub open-source repositories and starter-friendly 'good first issues'."""
    skills = list(request.skills)
    domain = request.domain
    seniority = request.seniorityLevel

    if request.jobSeekerId and not skills and state.db:
        stored = state.db.get_candidate_by_external_id(request.jobSeekerId)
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


@router.post("/interview/start", response_model=MockInterviewSession, dependencies=[Depends(verify_api_key)])
async def start_mock_interview(request: InterviewStartRequest):
    """Starts an AI mock interview anchored in the candidate's real CV projects and target role."""
    profile = await resolve_candidate_profile(
        job_seeker_id=request.jobSeekerId,
        cv_path=request.cvPath,
        inline_profile=request.profile
    )
    coach = state.interview_coach or MockInterviewCoach()
    return await run_in_threadpool(
        coach.start_interview,
        profile=profile,
        target_role=request.targetRole,
        company=request.company,
        question_count=request.questionCount
    )


@router.post("/interview/evaluate-answer", response_model=AnswerEvaluationResult, dependencies=[Depends(verify_api_key)])
def evaluate_interview_answer(request: InterviewEvaluateRequest):
    """Evaluates a candidate's mock interview response with score (0-10) and model answer tips."""
    coach = state.interview_coach or MockInterviewCoach()
    return coach.evaluate_answer(
        question_text=request.questionText,
        candidate_answer=request.candidateAnswer,
        target_role=request.targetRole,
        expected_key_points=request.expectedKeyPoints
    )
