"""
=============================================================================
src/api/routes/cv.py - CV Extraction, ATS Evaluation & Optimized CV Builder
=============================================================================
"""

import os
import re
import shutil
import tempfile
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from src.ats_scorer import ATSCompatibilityScorer, ATSScoreResult
from src.cv_builder import ATSCVBuilder
from src.api.schemas import ParseCvRequest, ATSEvaluateRequest, BuildOptimizedCvRequest
from src.api.security import (
    verify_api_key,
    resolve_cv_file,
    cleanup_temp,
    ALLOWED_CV_EXTENSIONS,
)
from src.api.services import state, resolve_candidate_profile

router = APIRouter(tags=["CV Intelligence & ATS"])


@router.post("/parse-cv", status_code=status.HTTP_200_OK, dependencies=[Depends(verify_api_key)])
async def parse_cv(request: ParseCvRequest):
    """Parses a CV from a URL or local path, persists candidate profile, and returns backend JSON."""
    file_path, temp_file = await resolve_cv_file(request.url)
    try:
        profile = await run_in_threadpool(state.extractor.extract_from_file, file_path)
        if state.db:
            state.db.save_candidate(profile.model_dump(), source_filename=request.url, external_id=request.jobSeekerId)
        return profile.to_masarak_dict(request.jobSeekerId)
    finally:
        cleanup_temp(temp_file)


@router.post("/parse-cv/upload", status_code=status.HTTP_200_OK, dependencies=[Depends(verify_api_key)])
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
        profile = await run_in_threadpool(state.extractor.extract_from_file, temp_file.name)
        if state.db:
            state.db.save_candidate(profile.model_dump(), source_filename=file.filename or "", external_id=jobSeekerId)
        return profile.to_masarak_dict(jobSeekerId)
    finally:
        cleanup_temp(temp_file.name)


@router.post("/evaluate/ats", response_model=ATSScoreResult, dependencies=[Depends(verify_api_key)])
async def evaluate_ats(request: ATSEvaluateRequest):
    """Evaluates a CV file (local or HTTP URL) against enterprise ATS criteria and optional target JD."""
    file_path, temp_file = await resolve_cv_file(request.cvPath)
    try:
        profile = await run_in_threadpool(state.extractor.extract_from_file, file_path)
        return await run_in_threadpool(
            ATSCompatibilityScorer.evaluate,
            profile,
            target_job_description=request.targetJobDescription
        )
    finally:
        cleanup_temp(temp_file)


@router.post("/evaluate/ats/upload", response_model=ATSScoreResult, dependencies=[Depends(verify_api_key)])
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
        profile = await run_in_threadpool(state.extractor.extract_from_file, temp_file.name)
        return await run_in_threadpool(
            ATSCompatibilityScorer.evaluate,
            profile,
            target_job_description=targetJobDescription
        )
    finally:
        cleanup_temp(temp_file.name)


@router.post("/cv/build-optimized", dependencies=[Depends(verify_api_key)])
async def build_optimized_cv(request: BuildOptimizedCvRequest):
    """Builds and downloads an ATS-compliant optimized CV (PDF or DOCX) applying Google XYZ makeovers."""
    profile = await resolve_candidate_profile(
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
