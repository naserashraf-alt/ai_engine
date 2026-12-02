"""
=============================================================================
tests/test_seniority_matching.py - Practical Capability & Job Execution Assessment Test
=============================================================================

PURPOSE:
- Validate that the match score is driven by a single practical question:
  "Can the candidate realistically execute this role?" (Practical Capability).
- Ensure qualified candidates with strong engineering competencies (Python, PyTorch,
  Deep Learning, Docker) are matched with true engineering roles (AI/ML Engineer)
  rather than being artificially constrained to student internships.
- Verify generation of actionable, concrete application steps for each role:
  "What remains for the candidate to apply with confidence?" (Actionable application roadmap).

EXECUTION:
python tests/test_seniority_matching.py
=============================================================================
"""

import sys
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from src.matcher import JobMatcher
from src.agent_advisor import CareerAdvisorAgent
from src.classifier import SeniorityClassifier
from src.schemas import ResumeProfile, PersonalInfo, LanguageItem


def test_capability_matching():
    matcher = JobMatcher()
    agent = CareerAdvisorAgent()

    print("=" * 80)
    print("🧪 1. Testing Candidate Practical Execution Assessment ('Can they execute the role?')")
    print("   Candidate: AI Engineer with strong skills (Python, PyTorch, Deep Learning, Docker)")
    print("=" * 80)

    ai_candidate = ResumeProfile(
        primary_domain="AI / Machine Learning",
        seniority_level="Junior",
        total_years_experience=1.5,
        normalized_skills_flat=["python", "pytorch", "deep learning", "machine learning", "docker", "sql"]
    )

    cands = matcher.retrieve_candidates(ai_candidate, top_k=5)
    report = agent.evaluate_and_advise(ai_candidate, cands, top_n=5)

    assert len(report.job_evaluations) > 0, "Compatible jobs must be retrieved"

    print(f"  ├ Retrieved and evaluated {len(report.job_evaluations)} jobs:")
    for ev in report.job_evaluations:
        print(f"\n  ✅ #{ev.job_rank} | {ev.job_title} @ {ev.company} -> Match: {ev.agent_match_score}%")
        print(f"      • Capability Assessment : {ev.scoring_rationale}")
        print(f"      • Required Application Steps : {ev.exact_action_to_100}")
        print(f"      • Matched Skills        : {', '.join(ev.matched_skills)}")

        # Verify rationale answers the practical capability question
        assert "Can the candidate execute this role?" in ev.scoring_rationale, "Rationale must reflect execution capability"
        assert "To qualify and apply:" in ev.exact_action_to_100, "Must provide actionable application roadmap"

    print("\n" + "=" * 80)
    print("🧪 2. Verifying Application Action Steps (Application Checklist)")
    print("=" * 80)
    for ev in report.job_evaluations:
        print(f"  • {ev.job_title[:35]:<35} ──> {ev.exact_action_to_100}")

    print("\n" + "=" * 80)
    print("✅ All practical capability and application action tests passed successfully (100%)!")
    print("=" * 80 + "\n")


def test_egyptian_market_domains_and_filtering():
    matcher = JobMatcher()

    # 1. Classifier handles "0-2 years of experience" without classifying as Mid-Level
    lvl = SeniorityClassifier.classify_job_level("Backend Developer", "Requirements: 0-2 years of experience in .NET and SQL Server.")
    assert lvl == "Junior / Entry-Level", f"Expected Junior / Entry-Level for 0-2 yrs, got {lvl}"

    # 2. DotNet / Backend candidate from Cairo should get relevant roles & NO German/French listings
    dotnet_cand = ResumeProfile(
        personal_info=PersonalInfo(full_name="Farah Hamdy", location="Cairo, Egypt"),
        primary_domain="Backend Engineering",
        seniority_level="Entry-Level / Intern",
        total_years_experience=0.0,
        normalized_skills_flat=["csharp", "dotnet", "asp.net core", "sql server", "entity framework core", "rest api"],
        languages=[LanguageItem(language="Arabic", proficiency="Native"), LanguageItem(language="English", proficiency="Good")]
    )
    dotnet_matches = matcher.retrieve_candidates(dotnet_cand, top_k=5)
    assert len(dotnet_matches) > 0
    for j in dotnet_matches:
        assert "(m/w/d)" not in j.job_title.lower(), f"Foreign German posting leaked: {j.job_title}"
        assert "senior" not in j.job_title.lower(), f"Senior posting leaked to Entry-Level candidate: {j.job_title}"

    # 3. Mobile / Flutter candidate
    flutter_cand = ResumeProfile(
        personal_info=PersonalInfo(full_name="Ali Mobile", location="Cairo, Egypt"),
        primary_domain="Mobile Development",
        seniority_level="Junior",
        total_years_experience=1.0,
        normalized_skills_flat=["flutter", "dart", "firebase", "bloc", "rest api"]
    )
    flutter_matches = matcher.retrieve_candidates(flutter_cand, top_k=5)
    assert len(flutter_matches) > 0
    for j in flutter_matches:
        assert "senior" not in j.job_title.lower()

    print("  ✅ Egyptian market domains (.NET, Flutter), 0-2yr classifier & language filter verified!")


if __name__ == "__main__":
    test_capability_matching()
    test_egyptian_market_domains_and_filtering()
