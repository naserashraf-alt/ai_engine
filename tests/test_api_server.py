"""
=============================================================================
tests/test_api_server.py - Integration Test Suite for FastAPI Microservice
=============================================================================
"""

import sys
import os
import shutil
import tempfile
import pytest
from fastapi.testclient import TestClient

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import src.api_server as api_server
import src.database as database_mod


def test_api_server_endpoints():
    print("=" * 80)
    print("🧪 Starting FastAPI Microservice Integration Tests (Isolated Temp DB)")
    print("=" * 80)

    # Isolate tests from production data/processed/jobs.db so pytest never pollutes candidate/report tables
    prod_db_path = api_server.DB_PATH
    with tempfile.TemporaryDirectory() as tmpdir:
        isolated_db_path = os.path.join(tmpdir, "test_jobs.db")
        if os.path.exists(prod_db_path):
            shutil.copy2(prod_db_path, isolated_db_path)

        orig_api_db = api_server.DB_PATH
        orig_default_db = database_mod.JobsDatabase.DEFAULT_DB_PATH
        api_server.DB_PATH = isolated_db_path
        database_mod.JobsDatabase.DEFAULT_DB_PATH = isolated_db_path
        api_server.matching_results_cache.clear()
        try:
            _run_api_assertions()
        finally:
            api_server.DB_PATH = orig_api_db
            database_mod.JobsDatabase.DEFAULT_DB_PATH = orig_default_db
            api_server.matching_results_cache.clear()


def _run_api_assertions():
    with TestClient(api_server.app) as client:
        # 1. Test Health Check
        print("\n🔹 1. Testing Health Check: GET /health")
        resp = client.get("/health")
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}"
        data = resp.json()
        assert data["status"] == "healthy"
        assert data["service"] in ["masarak_ai_engine", "yalla_neshtaghal_ai_engine", "ai_engine"]
        assert data["indexed_jobs_count"] >= 2500
        print(f"  ✅ Health check verified: {data['indexed_jobs_count']} active jobs indexed!")

        # 2. Test Direct Job Matching Endpoint
        print("\n🔹 2. Testing Direct Job Notification: POST /match/direct-job")
        direct_payload = {"jobId": "test-direct-job-uuid-12345"}
        resp = client.post("/match/direct-job", json=direct_payload)
        assert resp.status_code == 201, f"Expected 201, got {resp.status_code}"
        data = resp.json()
        assert data["type"] == "direct"
        assert data["status"] == "accepted"
        assert data["jobId"] == "test-direct-job-uuid-12345"
        assert data.get("requestId", "").startswith("matcher-direct-")
        print("  ✅ Immediate 201 Accepted response strictly matches backend contract (with requestId)!")

        # 3. Test Job Seeker Matching Endpoint
        print("\n🔹 3. Testing Job Seeker Recalculation: POST /match/job-seeker")
        seeker_payload = {
            "jobSeekerId": "test-job-seeker-uuid-67890",
            "requestId": "req-integration-001",
            "scrapedLookbackDays": 30
        }
        resp = client.post("/match/job-seeker", json=seeker_payload)
        assert resp.status_code == 201, f"Expected 201, got {resp.status_code}"
        data = resp.json()
        assert data["type"] == "job-seeker"
        assert data["status"] == "accepted"
        assert data["requestId"] == "req-integration-001"
        assert data["jobSeekerId"] == "test-job-seeker-uuid-67890"
        print("  ✅ Immediate 201 Accepted for candidate matching verified!")

        # 4. Test GitHub Verification Endpoint
        print("\n🔹 4. Testing Live GitHub Verification: POST /verify/github")
        gh_payload = {
            "githubUrl": "https://github.com/naserashraf-alt",
            "claimedSkills": ["python", "docker", "fastapi"]
        }
        resp = client.post("/verify/github", json=gh_payload)
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}"
        gh_data = resp.json()
        assert gh_data["username"] == "naserashraf-alt"
        assert "verified_languages" in gh_data
        print(f"  ✅ GitHub verification endpoint functional: {gh_data['proof_of_work_summary']}")

        # 5. Test Multipart CV Upload + DB Persistence + Synchronous Recommend Jobs + Career Report + Dossier Export
        cv_sample = os.path.join(BASE_DIR, "data", "sample_cvs", "Naser_Ashraf_Resume.pdf")
        if os.path.exists(cv_sample):
            print("\n🔹 5. Testing Multipart Upload: POST /parse-cv/upload")
            with open(cv_sample, "rb") as f:
                resp = client.post(
                    "/parse-cv/upload",
                    data={"jobSeekerId": "api-test-seeker-001"},
                    files={"file": ("Naser_Ashraf_Resume.pdf", f, "application/pdf")}
                )
            assert resp.status_code == 200, f"Upload failed: {resp.text}"
            parsed_data = resp.json()["data"]
            assert len(parsed_data.get("projects", [])) >= 1
            assert "primaryDomain" in parsed_data

            print("\n🔹 6. Testing Synchronous Recommendations: POST /recommend-jobs")
            rec_resp = client.post("/recommend-jobs", json={"jobSeekerId": "api-test-seeker-001", "topK": 3})
            assert rec_resp.status_code == 200, f"Recommend failed: {rec_resp.text}"
            rec_data = rec_resp.json()
            assert rec_data["totalMatched"] > 0

            print("\n🔹 7. Testing Full Career Report & PDF Export: POST /career-report & /export/dossier")
            rep_resp = client.post("/career-report", json={"jobSeekerId": "api-test-seeker-001", "topK": 3})
            assert rep_resp.status_code == 200
            report_json = rep_resp.json()
            assert "executive_arabic_summary" in report_json
            assert len(report_json["production_roadmap"]) == 3

            exp_resp = client.post("/export/dossier", json={"report": report_json, "format": "pdf"})
            assert exp_resp.status_code == 200
            assert exp_resp.headers["content-type"] == "application/pdf"
            assert exp_resp.content.startswith(b"%PDF")

            print("\n🔹 8. Testing Company Applicant Ranking: POST /match/rank-applicants")
            rank_resp = client.post("/match/rank-applicants", json={
                "jobTitle": "Junior Data Engineer",
                "requiredSkills": ["python", "sql", "dbt", "snowflake"],
                "experienceLevel": "Junior",
                "topK": 5
            })
            assert rank_resp.status_code == 200
            assert len(rank_resp.json()) >= 1

        # 9. Test Outreach, Jobs Search & Stats
        out_resp = client.post("/outreach/generate", json={
            "candidateName": "Naser Ashraf",
            "jobTitle": "Junior Data Engineer",
            "company": "Masarak Tech",
            "matchedSkills": ["python", "sql", "dbt"],
            "domain": "Data Engineering"
        })
        assert out_resp.status_code == 200
        assert "coverLetter" in out_resp.json() and "linkedinPitch" in out_resp.json()

        search_resp = client.get("/jobs/search", params={"q": "python", "limit": 5})
        assert search_resp.status_code == 200
        assert search_resp.json()["total"] > 0

        # FTS5 Special Tech-Symbol Safety & Geo Filtering Regression Checks
        for sym in [".NET", "C++", "C#", "front-end"]:
            sym_resp = client.get("/jobs/search", params={"q": sym, "limit": 5})
            assert sym_resp.status_code == 200, f"Search crashed on symbol '{sym}': {sym_resp.text}"
        geo_resp = client.get("/jobs/search", params={"q": "python", "country": "Egypt", "limit": 5})
        assert geo_resp.status_code == 200
        for job_row in geo_resp.json()["jobs"]:
            assert job_row.get("normalized_country") == "Egypt"

        # Path Traversal & Forbidden File Guard Check
        trav_resp = client.post("/parse-cv", json={"url": ".env", "jobSeekerId": "sec-test"})
        assert trav_resp.status_code == 403

        stats_resp = client.get("/jobs/stats")
        assert stats_resp.status_code == 200
        assert stats_resp.json()["total_jobs"] >= 2500

        changes_resp = client.get("/jobs/changes", params={"since": "2020-01-01 00:00:00", "limit": 5})
        assert changes_resp.status_code == 200
        assert changes_resp.json()["total"] >= 1

        # 11. Test Open-Source Recommendations, Mock Interview Simulator, and ATS CV Builder
        print("\n🔹 11. Testing Open-Source Recommender, Mock Interview & ATS CV Builder")
        os_resp = client.post("/github/open-source-recommendations", json={
            "skills": ["python", "fastapi", "dbt"],
            "domain": "Data Engineering",
            "seniorityLevel": "Junior",
            "limit": 3
        })
        assert os_resp.status_code == 200
        assert len(os_resp.json()["recommendations"]) >= 1

        if os.path.exists(cv_sample):
            iv_start = client.post("/interview/start", json={
                "jobSeekerId": "api-test-seeker-001",
                "targetRole": "Junior Data Engineer",
                "questionCount": 5
            })
            assert iv_start.status_code == 200
            iv_questions = iv_start.json()["questions"]
            assert len(iv_questions) == 5

            iv_eval = client.post("/interview/evaluate-answer", json={
                "questionText": "Walk me through your Medallion ELT pipeline architecture using AWS S3, dbt, and Snowflake.",
                "candidateAnswer": "In my Medallion architecture project I used AWS S3 for raw bronze ingestion, dbt incremental models for silver/gold transformations, and Snowflake clustering, reducing latency by 35% with automated schema tests.",
                "targetRole": "Junior Data Engineer",
                "expectedKeyPoints": ["AWS S3", "dbt", "Snowflake", "latency reduction", "schema tests"]
            })
            assert iv_eval.status_code == 200
            assert iv_eval.json()["score_out_of_10"] >= 6.0

            cv_pdf_resp = client.post("/cv/build-optimized", json={
                "jobSeekerId": "api-test-seeker-001",
                "format": "pdf"
            })
            assert cv_pdf_resp.status_code == 200
            assert cv_pdf_resp.content.startswith(b"%PDF")

            cv_docx_resp = client.post("/cv/build-optimized", json={
                "jobSeekerId": "api-test-seeker-001",
                "format": "docx"
            })
            assert cv_docx_resp.status_code == 200
            assert len(cv_docx_resp.content) > 1000

        # 10. Test Optional X-API-Key Guard
        os.environ["MASARAK_API_KEY"] = "secret-test-key"
        try:
            unauth = client.get("/jobs/stats")
            assert unauth.status_code == 401
            auth = client.get("/jobs/stats", headers={"X-API-Key": "secret-test-key"})
            assert auth.status_code == 200
        finally:
            os.environ.pop("MASARAK_API_KEY", None)


if __name__ == "__main__":
    test_api_server_endpoints()
    print("\n" + "=" * 80)
    print("🎉 All FastAPI Microservice Integration Tests passed 100%!")
    print("=" * 80)
