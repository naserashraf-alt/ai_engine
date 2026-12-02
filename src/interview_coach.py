"""
=============================================================================
src/interview_coach.py - AI Mock Interview Simulator & Answer Evaluator
=============================================================================

Purpose:
- Generates personalized Technical, Project Deep-Dive, and Behavioral
  interview questions anchored directly in the candidate's real CV projects
  and target job role.
- Evaluates candidate answers with structured feedback, score (0-10),
  missed technical points, and a model executive answer.
=============================================================================
"""

import os
import re
import json
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

from src.schemas import ResumeProfile

try:
    from google import genai
    from google.genai import types
    GOOGLE_GENAI_AVAILABLE = True
except ImportError:
    GOOGLE_GENAI_AVAILABLE = False


class InterviewQuestion(BaseModel):
    question_id: int
    category: str = Field(description="'Technical', 'Project Deep-Dive', or 'Behavioral'")
    difficulty: str = Field(default="Medium", description="'Easy', 'Medium', or 'Hard'")
    estimated_minutes: int = Field(default=3)
    question_text: str
    tags: List[str] = Field(default_factory=list)
    expected_key_points: List[str] = Field(default_factory=list)


class MockInterviewSession(BaseModel):
    candidate_name: str
    target_role: str
    seniority_level: str
    questions: List[InterviewQuestion]
    preparation_summary: str


class AnswerEvaluationResult(BaseModel):
    score_out_of_10: float = Field(ge=0.0, le=10.0)
    verdict: str = Field(description="'Strong', 'Good', 'Needs Improvement', or 'Incomplete'")
    strengths: List[str] = Field(default_factory=list)
    missing_points: List[str] = Field(default_factory=list)
    improvement_feedback: str
    suggested_model_answer: str


class MockInterviewCoach:
    """Interactive AI Interview Coach anchored in candidate CV projects and target role."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
        self.client = None
        if self.api_key and GOOGLE_GENAI_AVAILABLE:
            try:
                self.client = genai.Client(api_key=self.api_key)
            except Exception:
                self.client = None

    def start_interview(
        self,
        profile: ResumeProfile,
        target_role: Optional[str] = None,
        company: Optional[str] = None,
        question_count: int = 6
    ) -> MockInterviewSession:
        """Generates a structured interview session mixing Technical, Project Deep-Dive, and Behavioral questions."""
        role = target_role or profile.personal_info.headline or f"{profile.seniority_level} {profile.primary_domain}"
        seniority = profile.seniority_level or "Junior"
        skills = profile.normalized_skills_flat[:8] or ["software engineering", "sql"]
        cand_name = profile.personal_info.full_name or "Candidate"

        if self.client:
            try:
                projects_txt = "\n".join(
                    f"- {p.title}: {p.description} (Tech: {', '.join(p.technologies)})"
                    for p in profile.projects[:4]
                ) or "No explicit projects listed."
                prompt = (
                    f"Create {question_count} realistic technical and behavioral interview questions for {cand_name} "
                    f"applying to '{role}'{f' at {company}' if company else ''} ({seniority} level).\n"
                    f"Verified skills: {', '.join(skills)}\n"
                    f"Candidate Projects:\n{projects_txt}\n\n"
                    "Include at least 2 'Project Deep-Dive' questions referencing their actual project names, "
                    "2 'Technical' questions on their stack, and 2 'Behavioral' questions."
                )
                from src.schemas import generate_gemini_structured
                session, _ = generate_gemini_structured(
                    client=self.client,
                    primary_model=self.model,
                    contents=prompt,
                    response_model=MockInterviewSession,
                    temperature=0.3,
                )
                return session
            except Exception:
                pass

        # Deterministic high-quality fallback anchored in actual CV projects & stack
        questions: List[InterviewQuestion] = []
        qid = 1

        # 1. Project Deep-Dive Questions
        for proj in profile.projects[:2]:
            tech_str = ", ".join(proj.technologies[:3]) if proj.technologies else ", ".join(skills[:3])
            questions.append(InterviewQuestion(
                question_id=qid,
                category="Project Deep-Dive",
                difficulty="Medium",
                estimated_minutes=4,
                question_text=(
                    f"Walk me through your architecture for '{proj.title}'. Why did you choose {tech_str}, "
                    f"and how would you handle a 10x increase in data or user traffic?"
                ),
                tags=[proj.title[:30], "Architecture", "Scalability"],
                expected_key_points=[
                    f"Clear explanation of components built in {proj.title}",
                    f"Trade-offs behind choosing {tech_str}",
                    "Bottleneck identification (caching, indexing, async processing, or partitioning)",
                    "Testing and validation strategy"
                ]
            ))
            qid += 1

        # 2. Core Technical Questions from candidate skills
        primary_skill = skills[0] if skills else profile.primary_domain
        secondary_skill = skills[1] if len(skills) > 1 else "databases"
        questions.append(InterviewQuestion(
            question_id=qid,
            category="Technical",
            difficulty="Easy" if "junior" in seniority.lower() or "entry" in seniority.lower() else "Medium",
            estimated_minutes=3,
            question_text=(
                f"In a production {role} codebase using {primary_skill}, what are the most common performance pitfalls "
                f"you watch out for, and how do you debug them?"
            ),
            tags=[primary_skill, "Performance", "Debugging"],
            expected_key_points=[
                f"Core internals and best practices in {primary_skill}",
                "Profiling, logging, or query analysis techniques",
                "Concrete example of fixing latency or memory bottlenecks"
            ]
        ))
        qid += 1

        questions.append(InterviewQuestion(
            question_id=qid,
            category="Technical",
            difficulty="Medium",
            estimated_minutes=3,
            question_text=(
                f"How do you ensure data consistency, error handling, and security when integrating {secondary_skill} "
                f"into an automated backend or application workflow?"
            ),
            tags=[secondary_skill, "Reliability", "Security"],
            expected_key_points=[
                "Input validation, schema contracts, and parameterized queries",
                "Idempotency, transactions, or retry mechanisms",
                "Structured error handling and authentication checks"
            ]
        ))
        qid += 1

        # 3. Behavioral Questions (STAR method)
        behavioral_bank = [
            InterviewQuestion(
                question_id=qid,
                category="Behavioral",
                difficulty="Easy",
                estimated_minutes=3,
                question_text="Tell me about a challenging bug or technical roadblock you hit during a project and how you resolved it step by step.",
                tags=["Problem Solving", "Ownership", "Debugging"],
                expected_key_points=["Context/Situation", "Root-cause investigation process", "Concrete fix and lesson learned"]
            ),
            InterviewQuestion(
                question_id=qid + 1,
                category="Behavioral",
                difficulty="Easy",
                estimated_minutes=2,
                question_text="Describe a time you had to learn a brand-new framework or tool quickly to deliver a project milestone. How did you approach it?",
                tags=["Learning Agility", "Growth Mindset", "Delivery"],
                expected_key_points=["Structured learning strategy", "Applying concepts immediately in code", "Measurable final outcome"]
            )
        ]
        questions.extend(behavioral_bank)

        return MockInterviewSession(
            candidate_name=cand_name,
            target_role=role,
            seniority_level=seniority,
            questions=questions[:question_count],
            preparation_summary=(
                f"Tailored {min(question_count, len(questions))}-question mock interview for {role} "
                f"covering your real projects, core stack ({', '.join(skills[:4])}), and STAR behavioral scenarios."
            )
        )

    def evaluate_answer(
        self,
        question_text: str,
        candidate_answer: str,
        target_role: str = "Software Engineer",
        expected_key_points: Optional[List[str]] = None
    ) -> AnswerEvaluationResult:
        """Evaluates candidate's interview answer with actionable rubric feedback."""
        clean_answer = (candidate_answer or "").strip()
        key_points = expected_key_points or ["Technical accuracy", "Concrete examples", "Trade-offs or scalability"]

        if self.client and len(clean_answer) >= 10:
            try:
                prompt = (
                    f"Evaluate this candidate interview answer for the role '{target_role}'.\n"
                    f"Question: {question_text}\n"
                    f"Expected Key Points: {key_points}\n"
                    f"Candidate Answer: {clean_answer}\n\n"
                    "Score honestly from 0 to 10. Highlight strengths, exact missing points, constructive feedback, "
                    "and a concise model answer."
                )
                from src.schemas import generate_gemini_structured
                evaluation, _ = generate_gemini_structured(
                    client=self.client,
                    primary_model=self.model,
                    contents=prompt,
                    response_model=AnswerEvaluationResult,
                    temperature=0.2,
                )
                return evaluation
            except Exception:
                pass

        # Deterministic rubric evaluation
        words = clean_answer.split()
        word_count = len(words)
        if word_count < 8:
            return AnswerEvaluationResult(
                score_out_of_10=2.5,
                verdict="Incomplete",
                strengths=["Provided a direct initial response."],
                missing_points=key_points,
                improvement_feedback="Your answer is too brief for an interview setting. Use the STAR or Architecture breakdown (Context -> Approach -> Trade-offs -> Result).",
                suggested_model_answer=f"A strong answer for {target_role} should explicitly cover: {'; '.join(key_points)}."
            )

        ans_lower = clean_answer.lower()
        tech_signals = sum(
            1 for kw in (
                "latency", "cache", "redis", "index", "sql", "test", "pytest", "docker", "api",
                "async", "pipeline", "architecture", "database", "validation", "security", "scale", "performance"
            )
            if kw in ans_lower
        )
        has_metrics = bool(re.search(r'\b\d+(?:\.\d+)?%|\b\d+ms|\b\d+x\b', ans_lower))
        matched_kp = []
        missing_kp = []
        for kp in key_points:
            kp_tokens = [t.lower() for t in re.findall(r'[a-zA-Z]{4,}', kp)]
            if any(tok in ans_lower for tok in kp_tokens):
                matched_kp.append(f"Addressed: {kp}")
            else:
                missing_kp.append(kp)

        base_score = 4.5 + min(2.5, word_count / 25.0) + min(2.0, tech_signals * 0.5) + (1.0 if has_metrics else 0.0)
        score = round(min(9.8, max(3.0, base_score)), 1)

        if score >= 8.0:
            verdict = "Strong"
        elif score >= 6.5:
            verdict = "Good"
        else:
            verdict = "Needs Improvement"

        strengths = matched_kp[:3] or ["Clear communication structure and logical explanation."]
        if has_metrics:
            strengths.append("Included concrete quantifiable impact/metrics.")
        if tech_signals >= 2:
            strengths.append("Demonstrated practical production engineering vocabulary.")

        feedback = (
            "Great structured response!" if score >= 8.0
            else "Solid foundation. To reach a 9/10 answer, explicitly address missing trade-offs and mention measurable results from your projects."
        )

        return AnswerEvaluationResult(
            score_out_of_10=score,
            verdict=verdict,
            strengths=strengths,
            missing_points=missing_kp[:4],
            improvement_feedback=feedback,
            suggested_model_answer=(
                f"To elevate your answer for '{target_role}': Start by summarizing the problem context in 1 sentence, "
                f"explain your concrete technical choice ({'; '.join(key_points[:2])}), and conclude with a measurable result."
            )
        )
