# 🤖 مسارك (Masarak) — Autonomous Career Matching & Strategic Intelligence Engine

An enterprise-grade, end-to-end AI system designed to parse resumes (PDF/DOCX), match candidates with active live tech jobs using **Hybrid Retrieval (FTS5 + Dense Vector Similarity + RRF)**, calculate explainable match scores with a **Skill Graph Ontology**, and coordinate a **Multi-Agent AI Advisory System** (ATS Makeovers, 12-Week Roadmaps, and Recruiter Outreach).

---

## 🏗️ System Architecture

```mermaid
flowchart TD
    User["📄 Upload Resume (PDF / DOCX / Scanned)"] --> Reader["🔍 Universal Document Reader (PyMuPDF & python-docx)"]
    Reader --> Extractor["🤖 AI Resume Extractor (Gemini Pro / Multimodal OCR / Fallback)"]
    Extractor --> Profile["📊 Verified Pydantic V2 Resume Profile"]
    
    subgraph HybridMatching ["⚡ Hybrid Matching Engine"]
        Profile --> Sparse["⚡ Sparse SQLite FTS5 & Symbol Filter"]
        Profile --> Ontology["🧬 Skill Graph Ontology (Exact + Implied + Sibling)"]
        Profile --> Dense["🧠 Neural Embeddings (all-MiniLM-L6-v2) + TF-IDF"]
        Sparse --> RRF["🎯 Reciprocal Rank Fusion (RRF)"]
        Ontology --> RRF
        Dense --> RRF
    end

    RRF --> TopJobs["🏆 Top-K Ranked Opportunities"]

    subgraph MultiAgentSystem ["🧠 Collaborative Multi-Agent Advisory System"]
        TopJobs --> Orchestrator["👑 Career Orchestrator Agent"]
        Orchestrator --> AgentATS["🤖 ATS Specialist Agent (Google XYZ Formula)"]
        Orchestrator --> AgentRoadmap["🗺️ Skill Gap & Roadmap Architect (12-Week Plan)"]
        Orchestrator --> AgentOutreach["✉️ Recruiter Outreach Agent (Cover Letter & InMail)"]
    end

    AgentATS --> Report["📊 Comprehensive Career Dossier"]
    AgentRoadmap --> Report
    AgentOutreach --> Report

    Report --> UI["🖥️ Streamlit Executive Dashboard (3 Tabs + Side-by-Side Matrix)"]
    Report --> Exporter["📁 Multi-Format Exporter (PDF • DOCX • Markdown • JSON)"]
```

---

## 📊 Quantitative Scientific Benchmark (Evaluation)

The system was evaluated against standard technical benchmarks across major engineering domains:

| Domain Tested | Precision@5 (%) | First Hit Rank | Mean Reciprocal Rank (MRR) |
| :--- | :---: | :---: | :---: |
| **AI / Machine Learning** | **100.0%** | Rank 1 | **1.000** |
| **Frontend Engineering** | **100.0%** | Rank 1 | **1.000** |
| **Backend Engineering** | **100.0%** | Rank 1 | **1.000** |
| **Overall System Average** | **100.0%** | **Rank 1** | **1.000** |

*To reproduce benchmark results:*
```bash
python scripts/evaluate_benchmark.py
```

---

## 🌟 Key Innovations & Engineering Highlights

1. **Hybrid Retrieval (Sparse + Neural + RRF):**
   - Eliminates cross-domain noise using strict word-boundary regex domain gating.
   - Leverages SQLite FTS5 + symbol-safe matching (`.NET`, `C++`, `C#`, `front-end`).
   - Blends **`all-MiniLM-L6-v2` (FastEmbed ONNX)** neural similarity with TF-IDF cosine similarity.
   - Fuses rankings using **Reciprocal Rank Fusion ($k=60$)**.

2. **Skill Graph Ontology (`src/skills_ontology.py`):**
   - **Canonicalization:** Standardizes aliases (`k8s` $\rightarrow$ `kubernetes`, `genai` $\rightarrow$ `generative ai`).
   - **Hierarchical Implications:** Implicit skill credit (e.g., `PyTorch` $\implies$ `Python`, `Deep Learning`, `Machine Learning`).
   - **Sibling Substitution:** Awards partial credit (65-85%) for transferable sibling tools (e.g., `PostgreSQL` $\leftrightarrow$ `MySQL`, `PyTorch` $\leftrightarrow$ `TensorFlow`).

3. **Multi-Agent Advisory Architecture (`src/agent_advisor.py`):**
   - **ATS Specialist Agent:** Rewrites resume achievements according to the Google XYZ Formula:  
     $$\text{Accomplished [X], as measured by [Y], by doing [Z]}$$
   - **Skill Gap Architect:** Constructs actionable 12-week upskilling roadmaps with specific capstone project deliverables.
   - **Outreach Agent:** Generates personalized executive cover letters and LinkedIn InMail pitches.

4. **Multi-Format Export Manager (`src/export_manager.py`):**
   - 📥 **PDF:** Printable executive dossier generated via ReportLab Platypus.
   - 📄 **Word (.docx):** Editable Microsoft Word document with formatted tables and headings.
   - 📝 **Markdown (.md):** Developer-ready GitHub Flavored Markdown summary.
   - 💾 **JSON:** Complete strongly-typed intelligence payload.

---

## 📂 Project Directory Structure

```text
ai_engine-main/
├── app.py                             # Streamlit Executive Dashboard Entrypoint (:8501)
├── run_api.py                         # FastAPI Microservice Launcher (:8000)
├── config.py                          # Central Paths & Env Config
├── requirements.txt                   # Complete Python Dependencies
├── Dockerfile / docker-compose.yml    # Production Container Deployment
├── docs/                              # Architecture, Arabic Docs, Thesis & .NET Integration Guide
│   └── DOTNET_BACKEND_INTEGRATION.md  # Full C# DTOs, HttpClient & Webhook Contract
├── data/
│   ├── processed/
│   │   ├── jobs.db                    # SQLite Database with FTS5 (Auto-Bootstrapped)
│   │   ├── jobs_dataset.json          # Verified Active Tech Jobs (Egypt, Gulf & Remote)
│   │   ├── job_embeddings.npz         # Precomputed 384-d all-MiniLM-L6-v2 Vectors
│   │   └── by_country/                # Geographic partition JSON files
│   └── sample_cvs/                    # Test Resumes (PDF & DOCX)
├── src/
│   ├── api/                           # Modular FastAPI App (routes, schemas, security, services)
│   ├── db/                            # Modular SQLite + FTS5 Layer (connection, jobs & candidates repos)
│   ├── ui/                            # Modular Streamlit UI Components (matching, explorer, history)
│   ├── ai_extractor.py                # Multi-Provider CV Extractor (Gemini 3.8/4 / OpenAI / Fallback)
│   ├── matcher.py                     # Hybrid Precision Matcher (FastEmbed Neural + TF-IDF + RRF)
│   ├── agent_advisor.py               # Multi-Agent Orchestrator (ATS, Roadmap, Outreach)
│   ├── ats_scorer.py                  # Enterprise ATS & Target JD Scorer
│   ├── cv_builder.py                  # ATS-Compliant Optimized CV Generator (PDF & DOCX)
│   ├── interview_coach.py             # Project-Anchored Mock Interview Simulator
│   ├── github_verifier.py             # Live GitHub Proof-of-Work & Open-Source Recommender
│   └── schemas.py                     # Pydantic V2 Contracts & Resilient Gemini Helper
├── scripts/
│   ├── cli/                           # Standalone CLI Tools (extract_cv.py, run_agent.py)
│   ├── docs/                          # Academic PDF & DOCX Documentation Generators
│   ├── archive/                       # Legacy One-Off Migration & Filter Scripts
│   ├── build_embeddings.py            # Precompute all-MiniLM-L6-v2 ONNX Embeddings
│   ├── clean_closed_jobs.py           # Async TTL Job Link Cleaner + O(1) Bulk Diff
│   ├── collect_jobs.py                # Multi-Source Live Job Scraper
│   ├── evaluate_benchmark.py          # Quantitative P@5 & MRR Benchmark
│   └── migrate_to_db.py               # SQLite Migration & FTS5 Index Builder
└── tests/                             # Full Pytest Verification Suite
```

---

## 🚀 Quick Start & Deployment

### Option A: Local Execution (Recommended for Development)

1. **Activate Virtual Environment & Install Dependencies:**
   ```bash
   # Using standard venv or uv
   pip install -r requirements.txt
   ```

2. **(Optional) Configure Environment in `.env` (copy `.env.example`):**
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   GEMINI_MODEL=gemini-3.8-flash
   AI_PROVIDER=gemini
   MASARAK_API_KEY=
   WEBHOOK_SECRET=
   MATCHING_DIRECT_CALLBACK_URL=http://localhost:5000/internal/matching/direct/completed
   MATCHING_SCRAPED_CALLBACK_URL=http://localhost:5000/internal/matching/scraped/completed
   ```

3. **Build Database & Neural Embeddings (if needed):**
   ```bash
   python scripts/migrate_to_db.py
   python scripts/build_embeddings.py
   ```

4. **Launch FastAPI Backend Microservice (`:8000`) &/or Streamlit Dashboard (`:8501`):**
   ```bash
   # Launch FastAPI Microservice for .NET Integration (Swagger at http://localhost:8000/docs)
   python run_api.py

   # Or launch Streamlit Dashboard (http://localhost:8501)
   streamlit run app.py
   ```

---

### Option B: Docker Deployment (Single-Command Execution)

Run on any machine without installing Python:
```bash
docker compose up --build
```
Access the application at `http://localhost:8501`.

---

## 🧪 Running Automated Tests

```bash
# Full Automated Pytest Suite (API, DB, ATS, Extractor, Domain Matching)
pytest -v

# Academic Quantitative Benchmark
python scripts/evaluate_benchmark.py
```
