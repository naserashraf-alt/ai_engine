"""
=============================================================================
src/api/schemas.py - Request & Response Pydantic Contracts for Masarak API
=============================================================================
"""

from typing import Optional, List
from pydantic import BaseModel, Field

from src.schemas import ResumeProfile, CareerAgentReport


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
