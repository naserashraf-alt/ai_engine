"""
=============================================================================
src/github_verifier.py - Real-Time GitHub Proof-of-Work Verification Engine
=============================================================================

Purpose:
- Verifies candidate code artifacts directly against their public GitHub profile.
- Validates claimed CV technologies against actual languages used in live repositories.
- Computes a verifiable Proof-of-Work Score and provides hiring committees with
  empirical evidence of practical engineering delivery.
=============================================================================
"""

import re
import httpx
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field


class VerifiedRepository(BaseModel):
    name: str = Field(description="Repository name")
    language: Optional[str] = Field(default=None, description="Primary programming language")
    stars_count: int = Field(default=0, description="Stargazers count")
    description: Optional[str] = Field(default=None, description="Repository overview")
    url: str = Field(description="Direct URL to repository")


class GitHubVerificationReport(BaseModel):
    username: str = Field(description="GitHub username")
    is_valid_user: bool = Field(default=False, description="Whether GitHub profile was reached")
    public_repos_count: int = Field(default=0, description="Number of public repositories")
    verified_languages: List[str] = Field(default_factory=list, description="Languages confirmed in public repositories")
    top_repositories: List[VerifiedRepository] = Field(default_factory=list, description="Top active public repositories")
    verified_skills_overlap: List[str] = Field(default_factory=list, description="Skills in CV confirmed by actual code repositories")
    proof_of_work_summary: str = Field(description="Human-readable assessment of verifiable code output")


class OpenSourceIssue(BaseModel):
    number: int = Field(description="Issue number")
    title: str = Field(description="Issue title")
    url: str = Field(description="Direct URL to the GitHub issue")
    labels: List[str] = Field(default_factory=list, description="Issue labels such as good first issue")


class OpenSourceProjectRecommendation(BaseModel):
    full_name: str = Field(description="Owner/Repo name")
    description: str = Field(default="", description="Repository summary")
    language: Optional[str] = Field(default=None, description="Primary programming language")
    stars_count: int = Field(default=0, description="Star count")
    url: str = Field(description="Direct repository URL")
    tags: List[str] = Field(default_factory=list, description="Matched stack and difficulty tags")
    starter_issues: List[OpenSourceIssue] = Field(default_factory=list, description="Starter-friendly issues")


class OpenSourceRecommendationsReport(BaseModel):
    target_domain: str
    seniority_level: str
    matched_topics: List[str] = Field(default_factory=list)
    recommendations: List[OpenSourceProjectRecommendation] = Field(default_factory=list)
    source_mode: str = Field(default="live_github_api", description="'live_github_api' or 'curated_fallback'")


class GitHubProofOfWorkVerifier:
    """Verifies candidate technical claims by inspecting live GitHub profiles."""

    GITHUB_API_BASE = "https://api.github.com"

    @classmethod
    def extract_username(cls, github_url: Optional[str]) -> Optional[str]:
        """Extracts username from GitHub profile URL."""
        if not github_url:
            return None
        match = re.search(r'github\.com/([a-zA-Z0-9_-]+)/?$', github_url.strip())
        if match:
            user = match.group(1).lower()
            if user not in ["features", "topics", "explore", "trending", "pricing"]:
                return match.group(1)
        return None

    @classmethod
    async def verify_candidate(
        cls,
        github_url: Optional[str],
        claimed_skills: List[str],
        timeout_seconds: float = 6.0
    ) -> GitHubVerificationReport:
        """
        Queries public GitHub API asynchronously to inspect repositories and languages.
        Gracefully handles offline environments, rate limits, or invalid URLs.
        """
        username = cls.extract_username(github_url)
        if not username:
            return GitHubVerificationReport(
                username="N/A",
                is_valid_user=False,
                proof_of_work_summary="No valid GitHub profile URL provided in resume."
            )

        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "Masarak-AI-Engine-Verifier/2.0"
        }

        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                # 1. Fetch user profile
                user_resp = await client.get(f"{cls.GITHUB_API_BASE}/users/{username}", headers=headers)
                if user_resp.status_code != 200:
                    return GitHubVerificationReport(
                        username=username,
                        is_valid_user=False,
                        proof_of_work_summary=f"GitHub profile '{username}' returned HTTP {user_resp.status_code}."
                    )

                user_data = user_resp.json()
                public_repos = user_data.get("public_repos", 0)

                # 2. Fetch latest repositories
                repos_resp = await client.get(
                    f"{cls.GITHUB_API_BASE}/users/{username}/repos?per_page=15&sort=updated",
                    headers=headers
                )

                top_repos: List[VerifiedRepository] = []
                detected_languages: set = set()

                if repos_resp.status_code == 200:
                    raw_repos = repos_resp.json()
                    for r in raw_repos:
                        lang = r.get("language")
                        if lang:
                            detected_languages.add(lang.strip())

                        top_repos.append(VerifiedRepository(
                            name=r.get("name", ""),
                            language=lang,
                            stars_count=r.get("stargazers_count", 0),
                            description=r.get("description"),
                            url=r.get("html_url", "")
                        ))

                # Sort top repos by stars then name
                top_repos.sort(key=lambda x: x.stars_count, reverse=True)

                # 3. Check overlap with claimed CV skills
                claimed_lower = {s.lower().strip() for s in claimed_skills if s}
                verified_overlap = []
                for lang in detected_languages:
                    lang_lower = lang.lower()
                    if lang_lower in claimed_lower:
                        verified_overlap.append(lang)

                summary = (
                    f"Verified {len(detected_languages)} active programming languages across "
                    f"{public_repos} public repositories. "
                    f"Code confirmation found for: {', '.join(verified_overlap) if verified_overlap else 'General Software Projects'}."
                )

                return GitHubVerificationReport(
                    username=username,
                    is_valid_user=True,
                    public_repos_count=public_repos,
                    verified_languages=sorted(list(detected_languages)),
                    top_repositories=top_repos[:6],
                    verified_skills_overlap=sorted(verified_overlap),
                    proof_of_work_summary=summary
                )

        except Exception as e:
            return GitHubVerificationReport(
                username=username,
                is_valid_user=False,
                proof_of_work_summary=f"Could not reach GitHub API ({e}). Candidate offline evaluation preserved."
            )

    @classmethod
    async def recommend_open_source_projects(
        cls,
        skills: List[str],
        domain: str = "Software Engineering",
        seniority_level: str = "Junior",
        limit: int = 6,
        timeout_seconds: float = 7.0
    ) -> OpenSourceRecommendationsReport:
        """
        Finds active GitHub open-source repositories and starter-friendly
        'good first issue' tickets tailored to the candidate's stack.
        Falls back gracefully to curated domain repositories if offline/rate-limited.
        """
        clean_skills = [s.strip().lower() for s in skills if s and s.strip()]
        primary_topic = clean_skills[0] if clean_skills else "python"
        lang_candidates = {
            "python": "Python", "pytorch": "Python", "fastapi": "Python", "django": "Python", "dbt": "Python",
            "typescript": "TypeScript", "react": "TypeScript", "next.js": "TypeScript", "angular": "TypeScript",
            "javascript": "JavaScript", "node.js": "JavaScript", "vue.js": "JavaScript",
            "flutter": "Dart", "dart": "Dart",
            "csharp": "C#", "dotnet": "C#", "asp.net core": "C#",
            "java": "Java", "spring boot": "Java", "go": "Go", "php": "PHP", "laravel": "PHP"
        }
        target_lang = next((lang_candidates[s] for s in clean_skills if s in lang_candidates), "Python")

        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "Masarak-AI-Engine-Recommender/2.1"
        }
        recommendations: List[OpenSourceProjectRecommendation] = []
        source_mode = "live_github_api"

        try:
            query = f'language:"{target_lang}" good-first-issues:>1 stars:>500'
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.get(
                    f"{cls.GITHUB_API_BASE}/search/repositories",
                    params={"q": query, "sort": "stars", "order": "desc", "per_page": min(limit, 8)},
                    headers=headers
                )
                if resp.status_code == 200:
                    items = resp.json().get("items", [])
                    for item in items[:limit]:
                        full_name = item.get("full_name", "")
                        issues_list: List[OpenSourceIssue] = []
                        try:
                            iss_resp = await client.get(
                                f"{cls.GITHUB_API_BASE}/repos/{full_name}/issues",
                                params={"labels": "good first issue", "state": "open", "per_page": 2},
                                headers=headers
                            )
                            if iss_resp.status_code == 200:
                                for iss in iss_resp.json()[:2]:
                                    if "pull_request" not in iss:
                                        issues_list.append(OpenSourceIssue(
                                            number=iss.get("number", 0),
                                            title=iss.get("title", ""),
                                            url=iss.get("html_url", ""),
                                            labels=[lb.get("name", "") for lb in iss.get("labels", [])[:4]]
                                        ))
                        except Exception:
                            pass

                        recommendations.append(OpenSourceProjectRecommendation(
                            full_name=full_name,
                            description=(item.get("description") or "")[:220],
                            language=item.get("language"),
                            stars_count=item.get("stargazers_count", 0),
                            url=item.get("html_url", ""),
                            tags=[target_lang, f"Repository for {domain}", "Beginner-friendly issues available"],
                            starter_issues=issues_list
                        ))
        except Exception:
            recommendations = []

        if not recommendations:
            source_mode = "curated_fallback"
            curated_catalog = {
                "Frontend Engineering": [
                    ("freeCodeCamp/freeCodeCamp", "Open-source codebase and curriculum for modern web development.", "TypeScript", 412000),
                    ("vuejs/core", "Progressive JavaScript framework core repository.", "TypeScript", 48000),
                    ("shadcn-ui/ui", "Accessible UI components built with Radix and Tailwind CSS.", "TypeScript", 82000),
                ],
                "Mobile Development": [
                    ("flutter/samples", "A collection of Flutter examples and best-practice templates.", "Dart", 17800),
                    ("AppFlowy-IO/AppFlowy", "Open-source Flutter workspace alternative built with clean architecture.", "Dart", 61000),
                ],
                "Backend Engineering": [
                    ("fastapi/fastapi", "Modern, high-performance Python web framework for APIs.", "Python", 81000),
                    ("dotnet/aspnetcore", "ASP.NET Core is a cross-platform .NET framework for modern cloud apps.", "C#", 36000),
                ],
                "Data Engineering": [
                    ("dbt-labs/dbt-core", "Transform data in your warehouse using analytics engineering best practices.", "Python", 10500),
                    ("apache/airflow", "Platform to programmatically author, schedule, and monitor data workflows.", "Python", 38500),
                ],
                "AI / Machine Learning": [
                    ("scikit-learn/scikit-learn", "Machine learning in Python with clean production APIs.", "Python", 61000),
                    ("huggingface/transformers", "State-of-the-art Machine Learning for PyTorch and JAX.", "Python", 139000),
                ]
            }
            chosen = curated_catalog.get(domain) or curated_catalog["Backend Engineering"]
            for full_name, desc, lang, stars in chosen[:limit]:
                recommendations.append(OpenSourceProjectRecommendation(
                    full_name=full_name,
                    description=desc,
                    language=lang,
                    stars_count=stars,
                    url=f"https://github.com/{full_name}",
                    tags=[lang, f"Repository for {domain}", "Starter-friendly repository"],
                    starter_issues=[
                        OpenSourceIssue(
                            number=1,
                            title=f"Browse open 'good first issue' tickets in {full_name}",
                            url=f"https://github.com/{full_name}/issues?q=is%3Aopen+label%3A%22good+first+issue%22",
                            labels=["good first issue", lang.lower()]
                        )
                    ]
                ))

        return OpenSourceRecommendationsReport(
            target_domain=domain,
            seniority_level=seniority_level,
            matched_topics=clean_skills[:6] or [primary_topic],
            recommendations=recommendations[:limit],
            source_mode=source_mode
        )
