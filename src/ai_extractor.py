"""
=============================================================================
src/ai_extractor.py - AI Resume Extractor with Verified Tenure & Masarak Export
=============================================================================

Purpose:
- Parses and extracts structured candidate data from PDF/DOCX resumes.
- Features multimodal OCR fallback for scanned image documents.
- Calculates verified employment tenure from chronological dates.
- Normalizes technical skills using the Semantic Skill Ontology.
- Generates 100% compliant Masarak .NET backend payload (NlpParseCvResponse).

Supported AI Providers:
1. Google Gemini (Gemini 2.5 Pro, 2.0 Flash) via modern google-genai SDK.
2. OpenAI (GPT-4o, o3-mini).
3. Local LLMs via Ollama (llama3.2, deepseek-r1).
4. Offline Smart Heuristic Fallback engine.

Dependencies:
- Calls: src/pdf_reader.py, src/schemas.py, src/skills_ontology.py
- Imported in: src/api_server.py, app.py, run_agent.py, extract_cv.py
=============================================================================
"""

import os
import re
import sys
import json
import time
from typing import Optional, Dict, Any
from dotenv import load_dotenv

# Ensure UTF-8 output on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

# Load environment variables
load_dotenv()

from src.schemas import (
    ResumeProfile, PersonalInfo, ExperienceItem, EducationItem,
    ProjectItem, CertificationItem, LanguageItem, SkillsCategorized,
    calculate_tenure_from_experiences, calculate_internship_tenure, is_internship_or_training
)
from src.skills_ontology import SkillOntology
from src.pdf_reader import PDFReader

# Check modern Google GenAI SDK
GOOGLE_GENAI_AVAILABLE = False
try:
    from google import genai
    from google.genai import types
    GOOGLE_GENAI_AVAILABLE = True
except ImportError:
    pass

# Check legacy SDK only if google.genai is not available
LEGACY_GENAI_AVAILABLE = False
if not GOOGLE_GENAI_AVAILABLE:
    try:
        import google.generativeai as legacy_genai
        LEGACY_GENAI_AVAILABLE = True
    except ImportError:
        pass


SYSTEM_EXTRACTION_PROMPT = """You are an elite, highly accurate AI Resume & CV Information Extraction Engine.
Your task is to analyze the provided Curriculum Vitae (CV) / Resume and extract all relevant candidate data with zero hallucination.

EXTRACTION GUIDELINES:
1. Candidate Name: Extract the actual human full name accurately (do not confuse with company names or headers).
2. Contact Info: Accurately parse email, phone, location (city/country), and links (LinkedIn, GitHub, Portfolio, personal site).
3. Summary: Provide an executive summary of the candidate's career, strengths, and primary focus.
4. Domain & Seniority:
   - primary_domain: e.g. "AI / Machine Learning", "Backend Engineering", "Frontend Engineering", "Full Stack", "Data Science", "DevOps / Cloud", "Mobile Development", "Cybersecurity", "Embedded Systems".
   - seniority_level: Select from "Entry-Level / Intern", "Junior", "Mid-Level", "Senior", "Lead / Staff", "Director / Executive".
   - total_years_experience: Realistic float calculated based on the employment history timeline.
5. Skills Categorization:
   - technical_skills: Programming languages, core frameworks, libraries, databases.
   - tools_and_platforms: DevOps tools (Docker, K8s, CI/CD), cloud providers (AWS, GCP, Azure), OS, developer tools (Git, Jira).
   - soft_skills: Interpersonal, agile, problem solving, teamwork, leadership.
6. Work Experience:
   - Extract each role with job_title, company, location, start_date, end_date (or "Present"), is_current (bool), experience_type ("full_time", "part_time", "internship", "training", or "freelance"), and bullet points of key_achievements.
   - IMPORTANT: Do NOT count internships or training courses toward full-time total_years_experience. If the candidate is a student or fresh graduate with zero work history, set work_experience to [] and total_years_experience to 0.0. Never fabricate placeholder roles.
   - List specific technologies_used for each individual role if mentioned.
7. Education:
   - Extract degrees, fields of study, institutions, graduation dates, and GPA if present.
8. Projects & Certifications:
   - Extract all mentioned projects with title, description, and technologies.
   - Extract certifications with issuer and date.
9. Languages:
   - Extract spoken languages with proficiency (e.g., Native, Fluent, Intermediate).

Be rigorous, exhaustive, and adhere strictly to the JSON schema.
"""


class AIExtractor:
    """Multi-Provider AI Resume Extractor with guaranteed schema validation."""

    def __init__(
        self,
        provider: str = "gemini",
        model: Optional[str] = None,
        api_key: Optional[str] = None
    ):
        self.provider = (provider or os.getenv("AI_PROVIDER", "gemini")).lower().strip()
        self.api_key = api_key
        self.model = model
        self._init_provider()

    def _init_provider(self):
        """Initializes client based on the chosen provider."""
        if self.provider == "gemini":
            self.api_key = self.api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
            self.model = self.model or os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
            self.client = None
            if self.api_key and GOOGLE_GENAI_AVAILABLE:
                try:
                    self.client = genai.Client(api_key=self.api_key)
                except Exception as e:
                    print(f"⚠️ [Gemini Client Init Warning]: {e}")
        elif self.provider in ["openai", "chatgpt"]:
            self.api_key = self.api_key or os.getenv("OPENAI_API_KEY")
            self.model = self.model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        elif self.provider == "ollama":
            self.ollama_host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
            self.model = self.model or os.getenv("OLLAMA_MODEL", "llama3.2")

    def extract_from_pdf(self, pdf_path: str, prefer_multimodal: bool = True) -> ResumeProfile:
        """
        Extracts structured resume data from a PDF or DOCX file using AI.
        """
        start_time = time.time()
        
        # 1. Read document using Universal Document Reader (PDF / DOCX)
        meta = PDFReader.extract_text_and_meta(pdf_path)
        cleaned_text = meta["cleaned_text"]

        # Automatic Scanned Document OCR Detection
        is_scanned_image = len(cleaned_text.split()) < 30 and pdf_path.lower().endswith(".pdf")
        if is_scanned_image:
            prefer_multimodal = True
            meta["is_scanned_document"] = True

        profile: Optional[ResumeProfile] = None
        used_provider = self.provider
        used_model = self.model

        # 2. Dispatch to designated AI Provider
        if self.provider == "gemini":
            if self.api_key:
                profile = self._extract_with_gemini(pdf_path, cleaned_text, prefer_multimodal=prefer_multimodal)
            else:
                profile = self._extract_heuristic_fallback(
                    cleaned_text,
                    reason="GEMINI_API_KEY not configured. Set GEMINI_API_KEY in .env to use live Gemini AI."
                )
                used_provider = "heuristic_fallback"
                used_model = "regex_heuristic_v1"

        elif self.provider in ["openai", "chatgpt"]:
            if self.api_key:
                profile = self._extract_with_openai(cleaned_text)
            else:
                profile = self._extract_heuristic_fallback(
                    cleaned_text,
                    reason="OPENAI_API_KEY not configured. Set OPENAI_API_KEY in .env to use live OpenAI."
                )
                used_provider = "heuristic_fallback"
                used_model = "regex_heuristic_v1"

        elif self.provider == "ollama":
            profile = self._extract_with_ollama(cleaned_text)
            if profile is None:
                profile = self._extract_heuristic_fallback(
                    cleaned_text,
                    reason=f"Ollama server not reachable at {self.ollama_host}."
                )
                used_provider = "heuristic_fallback"
                used_model = "regex_heuristic_v1"

        else:
            profile = self._extract_heuristic_fallback(
                cleaned_text,
                reason=f"Unknown provider '{self.provider}'. Falling back to heuristic extractor."
            )
            used_provider = "heuristic_fallback"

        # 3. Post-Process & Normalize Flat Skills
        elapsed_sec = round(time.time() - start_time, 2)
        profile = self._normalize_skills_and_meta(profile, meta, used_provider, used_model, elapsed_sec)
        return profile

    # Universal alias for PDF and Word DOCX files
    extract_from_file = extract_from_pdf

    def _extract_with_gemini(self, pdf_path: str, cleaned_text: str, prefer_multimodal: bool = True) -> ResumeProfile:
        """Invokes Google Gemini with native structured JSON output."""
        prompt = f"{SYSTEM_EXTRACTION_PROMPT}\n\nResume Document Content:\n{cleaned_text}"

        try:
            if GOOGLE_GENAI_AVAILABLE and self.client:
                from src.schemas import generate_gemini_structured

                # Attempt multimodal PDF upload/bytes if preferred
                contents = []
                if prefer_multimodal and pdf_path.lower().endswith(".pdf") and os.path.getsize(pdf_path) < 15 * 1024 * 1024:
                    try:
                        pdf_bytes = PDFReader.get_pdf_bytes(pdf_path)
                        part = types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf")
                        contents = [part, SYSTEM_EXTRACTION_PROMPT]
                    except Exception:
                        contents = [prompt]
                else:
                    contents = [prompt]

                profile, model_used = generate_gemini_structured(
                    client=self.client,
                    primary_model=self.model,
                    contents=contents,
                    response_model=ResumeProfile,
                    temperature=0.1,
                )
                profile.extraction_metadata["resolved_model"] = model_used
                return profile

            elif LEGACY_GENAI_AVAILABLE:
                # Fallback to legacy SDK
                legacy_genai.configure(api_key=self.api_key)
                model_inst = legacy_genai.GenerativeModel(
                    self.model,
                    generation_config={"response_mime_type": "application/json"}
                )
                resp = model_inst.generate_content(prompt)
                return ResumeProfile.model_validate_json(resp.text)

        except Exception as e:
            print(f"⚠️ [Gemini API Exception]: {e}. Falling back to Smart Heuristic Extractor.")
            return self._extract_heuristic_fallback(cleaned_text, reason=str(e))

    def _extract_with_openai(self, cleaned_text: str) -> ResumeProfile:
        """Invokes OpenAI with JSON output format."""
        import requests
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        schema_json = json.dumps(ResumeProfile.model_json_schema())
        payload = {
            "model": self.model,
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
            "messages": [
                {
                    "role": "system",
                    "content": f"{SYSTEM_EXTRACTION_PROMPT}\n\nYou MUST respond with valid JSON strictly conforming to this JSON Schema:\n{schema_json}"
                },
                {
                    "role": "user",
                    "content": f"Extract all information from this resume:\n\n{cleaned_text}"
                }
            ]
        }
        
        try:
            resp = requests.post("https://api.openai.com/v1/chat/completions", headers=headers, json=payload, timeout=60)
            resp.raise_for_status()
            data = resp.json()
            raw_content = data["choices"][0]["message"]["content"]
            return ResumeProfile.model_validate_json(raw_content)
        except Exception as e:
            print(f"⚠️ [OpenAI API Exception]: {e}. Falling back to Smart Heuristic Extractor.")
            return self._extract_heuristic_fallback(cleaned_text, reason=str(e))

    def _extract_with_ollama(self, cleaned_text: str) -> Optional[ResumeProfile]:
        """Invokes local Ollama server."""
        import requests
        url = f"{self.ollama_host.rstrip('/')}/api/generate"
        schema_json = json.dumps(ResumeProfile.model_json_schema())
        prompt = (
            f"{SYSTEM_EXTRACTION_PROMPT}\n"
            f"Adhere strictly to this JSON Schema:\n{schema_json}\n\n"
            f"Resume Text:\n{cleaned_text}\n\n"
            f"Return JSON only:"
        )
        payload = {
            "model": self.model,
            "prompt": prompt,
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.1}
        }
        try:
            resp = requests.post(url, json=payload, timeout=90)
            if resp.status_code == 200:
                raw_json = resp.json().get("response", "{}")
                return ResumeProfile.model_validate_json(raw_json)
        except Exception as e:
            print(f"⚠️ [Ollama Connection Notice]: {e}")
            return None

    def _extract_heuristic_fallback(self, text: str, reason: str = "") -> ResumeProfile:
        """
        Smart, robust heuristic extraction for offline testing or when API keys are not provided.
        Ensures the pipeline never breaks and returns fully compliant schema objects without
        fabricating experience for students or fresh graduates.
        """
        # Collapse broken PDF bullet lines like "-\nDesigned..." into "- Designed..."
        normalized_text = re.sub(r'(?m)^[-•*]\s*\n+\s*', '- ', text)
        lines = [line.strip() for line in normalized_text.split('\n') if line.strip()]

        # 1. Candidate Name (Usually in the top 5 lines)
        full_name = "Candidate"
        for line in lines[:5]:
            candidate_line = re.sub(r'\s*\|\s*CV\b.*$', '', line, flags=re.IGNORECASE).strip()
            candidate_line = re.sub(r'^Candidate:\s*', '', candidate_line, flags=re.IGNORECASE).strip()
            # Handle "Sara Ahmed - Senior Frontend Engineer"
            if ' - ' in candidate_line and any(kw in candidate_line.lower() for kw in ['engineer', 'developer', 'scientist', 'analyst', 'designer', 'intern']):
                candidate_line = candidate_line.split(' - ', 1)[0].strip()
            if (
                candidate_line
                and not re.search(r'[@\+0-9/:\.]', candidate_line)
                and not re.search(r'\b(student|developer|engineer|scientist|analyst|curriculum vitae|resume)\b', candidate_line, re.IGNORECASE)
                and len(candidate_line) < 45
                and len(candidate_line.split()) >= 2
            ):
                full_name = candidate_line
                break

        # 1.1 Candidate Target Role Headline (Line near top)
        candidate_headline = ""
        headline_regex = re.compile(
            r'\b(data engineer|machine learning engineer|ai engineer|data scientist|data analyst|backend developer|back-end developer|frontend developer|front-end developer|full stack developer|fullstack developer|software engineer|cloud engineer|devops engineer|mobile developer|flutter developer|\.net.*developer|qa engineer|software tester|cybersecurity|ui/ux designer)\b',
            re.IGNORECASE
        )
        for line in lines[:6]:
            clean_hl = re.sub(r'^.*\|\s*(?=(?:\.net|back|front|full|data|ai|ml|mobile|flutter|software|qa|cyber|ui/ux))', '', line, flags=re.IGNORECASE).strip()
            if ' - ' in line and headline_regex.search(line):
                clean_hl = line.split(' - ', 1)[1].strip()
            if clean_hl.lower() == full_name.lower() or '@' in clean_hl or 'linkedin.com' in clean_hl.lower() or 'github.com' in clean_hl.lower():
                continue
            if headline_regex.search(clean_hl):
                candidate_headline = clean_hl
                break

        # 2. Email
        email_match = re.search(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', normalized_text)
        email = email_match.group(0) if email_match else None

        # 3. Phone
        phone_match = re.search(r'(\+?\d{1,3}[-.\s]?)?\(?\d{2,4}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,5}', normalized_text)
        phone = phone_match.group(0).strip() if phone_match else None

        # 3.1 Location (single-line city, country match)
        location = None
        loc_match = re.search(
            r'\b([A-Za-z][A-Za-z ]{1,22},\s*(?:Egypt|Saudi Arabia|KSA|UAE|United Arab Emirates|Germany|UK|United Kingdom|USA|United States|Remote))\b',
            normalized_text[:800],
            re.IGNORECASE
        )
        if loc_match:
            location = loc_match.group(1).strip()

        # 4. Links (support with or without https://)
        links = {}
        linkedin = re.search(r'((?:https?://)?(?:www\.)?linkedin\.com/in/[a-zA-Z0-9_-]+/?)', normalized_text, re.IGNORECASE)
        github = re.search(r'((?:https?://)?(?:www\.)?github\.com/[a-zA-Z0-9_-]+/?)', normalized_text, re.IGNORECASE)
        portfolio = re.search(r'((?:https?://)?[a-zA-Z0-9_-]+\.github\.io(?:/[a-zA-Z0-9_/-]*)?)', normalized_text, re.IGNORECASE)
        if linkedin:
            val = linkedin.group(1).rstrip('/')
            links['linkedin'] = val if val.startswith('http') else f"https://{val}"
        if github:
            val = github.group(1).rstrip('/')
            links['github'] = val if val.startswith('http') else f"https://{val}"
        if portfolio:
            val = portfolio.group(1).rstrip('/')
            links['portfolio'] = val if val.startswith('http') else f"https://{val}"

        # 5. Extract Technical Skills dictionary scan (including .NET, Flutter, QA, Security, Data)
        common_tech = [
            "python", "javascript", "typescript", "java", "c++", "c#", "go", "rust", "php", "dart",
            "react", "angular", "vue", "next.js", "redux", "tailwind css", "bootstrap", "html", "html5", "css", "css3",
            "node.js", "express", "express.js", "django", "fastapi", "flask", "spring boot",
            ".net", "asp.net", "asp.net core", "entity framework", "entity framework core", "laravel", "jwt", "rest api", "restful apis",
            "flutter", "react native", "firebase", "bloc", "riverpod",
            "sql", "sql server", "postgresql", "mysql", "oracle", "mongodb", "redis", "elasticsearch",
            "snowflake", "dbt", "etl", "elt", "data warehouse", "data warehousing", "data modeling", "power bi", "bigquery", "spark", "pyspark", "hadoop", "airflow", "kafka", "aws s3",
            "docker", "kubernetes", "aws", "gcp", "azure", "git", "github", "vs code", "linux", "ci/cd", "terraform",
            "pytorch", "tensorflow", "keras", "scikit-learn", "pandas", "numpy", "matplotlib", "machine learning", "deep learning", "nlp", "llm",
            "selenium", "cypress", "playwright", "jest", "pytest", "postman", "figma", "ccna", "networking"
        ]
        text_lower = normalized_text.lower()
        found_tech = []
        for t in common_tech:
            if t.startswith('.'):
                pat = r'(?:^|[\s,/\(])' + re.escape(t) + r'(?:\b|(?=[\s,/\)]))'
            elif t in ('c++', 'c#'):
                pat = r'(?:^|[\s,/\(])' + re.escape(t) + r'(?:$|[\s,/\).])'
            else:
                pat = r'\b' + re.escape(t) + r'\b'
            if re.search(pat, text_lower):
                found_tech.append(t)

        # 6. Determine Primary Domain (Priority to Explicit Headline)
        primary_domain = "Software Engineering"
        hl_lower = candidate_headline.lower()
        if "data engineer" in hl_lower:
            primary_domain = "Data Engineering"
        elif "data scientist" in hl_lower or "data analyst" in hl_lower:
            primary_domain = "Data Science"
        elif "machine learning" in hl_lower or "ai engineer" in hl_lower:
            primary_domain = "AI / Machine Learning"
        elif "backend" in hl_lower or "back-end" in hl_lower or ".net" in hl_lower:
            primary_domain = "Backend Engineering"
        elif "frontend" in hl_lower or "front-end" in hl_lower:
            primary_domain = "Frontend Engineering"
        elif "full stack" in hl_lower or "fullstack" in hl_lower:
            primary_domain = "Full Stack Engineering"
        elif "mobile" in hl_lower or "flutter" in hl_lower:
            primary_domain = "Mobile Development"
        elif "qa" in hl_lower or "tester" in hl_lower or "testing" in hl_lower:
            primary_domain = "QA / Software Testing"
        elif "cyber" in hl_lower or "security" in hl_lower:
            primary_domain = "Cybersecurity"
        elif "ui/ux" in hl_lower:
            primary_domain = "UI/UX Design"
        elif "devops" in hl_lower or "cloud" in hl_lower:
            primary_domain = "DevOps / Cloud Engineering"
        else:
            # Fallback by skill density
            if any(k in found_tech for k in ["snowflake", "dbt", "etl", "elt", "data warehouse", "data modeling"]):
                primary_domain = "Data Engineering"
            elif any(k in found_tech for k in ["pytorch", "tensorflow", "nlp", "llm"]):
                primary_domain = "AI / Machine Learning"
            elif any(k in found_tech for k in ["flutter", "dart", "react native"]):
                primary_domain = "Mobile Development"
            elif any(k in found_tech for k in [".net", "asp.net", "asp.net core", "entity framework", "c#", "laravel"]):
                primary_domain = "Backend Engineering"
            elif any(k in found_tech for k in ["react", "angular", "vue", "next.js", "typescript"]):
                if any(k in found_tech for k in ["node.js", "django", "fastapi", "postgresql", "mongodb"]):
                    primary_domain = "Full Stack Engineering"
                else:
                    primary_domain = "Frontend Engineering"
            elif any(k in found_tech for k in ["docker", "kubernetes", "aws", "terraform"]):
                primary_domain = "DevOps / Cloud Engineering"
            elif any(k in found_tech for k in ["django", "fastapi", "flask", "spring boot", "postgresql", "sql server"]):
                primary_domain = "Backend Engineering"

        # 7. Deep Section-by-Section Parsing for Real Resume Understanding
        sections = {}
        current_sec = 'HEADER'
        lines_raw = normalized_text.split('\n')
        header_pattern = re.compile(
            r'^(PROFESSIONAL SUMMARY|SUMMARY|PROFILE|OBJECTIVE|ABOUT ME|EDUCATION|PROFESSIONAL EXPERIENCE|EXPERIENCE|WORK EXPERIENCE|INTERNSHIPS & TRAINING|TRAINING & INTERNSHIPS|COURSES & TRAINING|TRAINING|TECHNICAL SKILLS|SKILLS|SOFT SKILLS|PROJECTS|KEY PROJECTS|CERTIFICATIONS & LANGUAGES|CERTIFICATES & ACTIVITIES|CERTIFICATIONS|LANGUAGES)\s*$',
            re.IGNORECASE
        )

        buf = []
        for line_r in lines_raw:
            l_str = line_r.strip()
            if header_pattern.match(l_str):
                sections[current_sec] = '\n'.join(buf).strip()
                current_sec = l_str.upper()
                buf = []
            else:
                buf.append(l_str)
        sections[current_sec] = '\n'.join(buf).strip()

        # Summary
        summary_text = (
            sections.get('PROFESSIONAL SUMMARY')
            or sections.get('SUMMARY')
            or sections.get('PROFILE')
            or sections.get('ABOUT ME')
            or ""
        )
        if summary_text:
            prof_summary = summary_text.replace('\n', ' ').strip()
        else:
            prof_summary = f"Software candidate specializing in {primary_domain} ({', '.join(found_tech[:6])})."

        # Education (extract graduation year and GPA cleanly)
        edu_text = sections.get('EDUCATION', '')
        edu_items = []
        if edu_text:
            edu_lines = [l.strip() for l in edu_text.split('\n') if l.strip()]
            inst_raw = edu_lines[0] if edu_lines else "University"
            inst = re.split(r'\s*\|\s*(?=\d{4})', inst_raw)[0].strip()
            deg = edu_lines[1] if len(edu_lines) > 1 else "Bachelor of Science"
            if '|' in deg:
                deg = deg.split('|')[0].strip()

            grad_year = None
            yr_matches = re.findall(r'\b(20\d{2})\b', edu_text)
            if yr_matches:
                grad_year = yr_matches[-1]  # Graduation / end year in range "2023 - 2027"

            gpa_str = None
            gpa_match = re.search(r'\bGPA[:\s]*(\d+(?:\.\d+)?)', edu_text, re.IGNORECASE)
            if gpa_match:
                gpa_str = gpa_match.group(1)

            field_study = "Computer Science & AI" if ("artificial intelligence" in edu_text.lower() or "cs" in edu_text.lower()) else "Computer Science"

            edu_items.append(EducationItem(
                institution=inst,
                degree=deg,
                field_of_study=field_study,
                graduation_year=grad_year,
                grade_or_gpa=gpa_str
            ))

        # Work Experience vs Internships & Training (Strictly Separated, NEVER fabricated)
        exp_items: list[ExperienceItem] = []

        def parse_experience_block(block_text: str, default_exp_type: str = "full_time") -> list[ExperienceItem]:
            items: list[ExperienceItem] = []
            if not block_text.strip():
                return items

            month_or_year_re = re.compile(
                r'^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|19\d{2}|20\d{2})',
                re.IGNORECASE
            )

            # Format A: "Role — Company\nDates\n\nBullets" (supports blank lines from PDFs)
            pat_a = re.compile(
                r'^([A-Za-z0-9][A-Za-z0-9 /&\.]+?)[ \t]*[—–-][ \t]*([A-Za-z0-9][A-Za-z0-9 \(\)\.&/\-]+?)[ \t]*\n+[ \t]*([^\n]+?)[ \t]*\n+((?:[ \t]*[-•*][^\n]*(?:\n+|$))+)',
                re.MULTILINE
            )
            for m in pat_a.finditer(block_text):
                role = m.group(1).strip()
                comp = m.group(2).strip()
                if month_or_year_re.match(role):
                    continue
                second_line = m.group(3).strip()
                bullet_text = m.group(4).strip()

                # Check if line 2 is actually dates or a first bullet
                if second_line.startswith(('-', '•', '*')):
                    dates = ""
                    bullet_text = second_line + "\n" + bullet_text
                else:
                    dates = second_line

                bullets = [b.strip().lstrip('-•* ') for b in bullet_text.split('\n') if len(b.strip()) > 3]
                is_intern = default_exp_type in ("internship", "training") or bool(re.search(r'\b(intern|internship|trainee|training|bootcamp)\b', f"{role} {comp}", re.IGNORECASE))
                items.append(ExperienceItem(
                    job_title=role,
                    company=comp,
                    start_date=dates or None,
                    is_current="present" in dates.lower(),
                    experience_type="internship" if is_intern else default_exp_type,
                    description=' '.join(bullets[:2]) if bullets else role,
                    key_achievements=bullets,
                    technologies_used=[t for t in found_tech if t in bullet_text.lower()][:6]
                ))

            # Format B: "Role at Company (Start - End)" (e.g., Sara Ahmed & test cases)
            pat_b = re.compile(
                r'(?:^|\n)[ \t]*[-•*]?[ \t]*([A-Za-z0-9 /&\.]+?)[ \t]+at[ \t]+([A-Za-z0-9 \.\(\)&]+?)[ \t]*\(([^)]+)\)[ \t]*\n((?:[ \t]*[-•*]?[ \t]*[^\n]+(?:\n|$))*)',
                re.MULTILINE
            )
            if not items:
                for m in pat_b.finditer(block_text):
                    role = m.group(1).strip()
                    comp = m.group(2).strip()
                    dates = m.group(3).strip()
                    bullet_text = m.group(4).strip()
                    bullets = [b.strip().lstrip('-•* ') for b in bullet_text.split('\n') if len(b.strip()) > 3]
                    is_intern = default_exp_type in ("internship", "training") or bool(re.search(r'\b(intern|internship|trainee|training|bootcamp)\b', f"{role} {comp}", re.IGNORECASE))
                    items.append(ExperienceItem(
                        job_title=role,
                        company=comp,
                        start_date=dates,
                        is_current="present" in dates.lower(),
                        experience_type="internship" if is_intern else default_exp_type,
                        description=' '.join(bullets[:2]) if bullets else role,
                        key_achievements=bullets,
                        technologies_used=[t for t in found_tech if t in bullet_text.lower()][:6]
                    ))

            # Format C: Role — Company directly followed by bullets (no date line, e.g. Farah "Coding Instructor — iSchool")
            if not items:
                pat_c = re.compile(
                    r'(?:^|\n)([A-Za-z0-9][A-Za-z0-9 /&\.]+?)[ \t]*[—–-][ \t]*([A-Za-z0-9][A-Za-z0-9 \(\)\.&/\-]+?)[ \t]*\n+((?:[ \t]*[-•*][^\n]*(?:\n+|$))+)',
                    re.MULTILINE
                )
                for m in pat_c.finditer(block_text):
                    role = m.group(1).strip()
                    comp = m.group(2).strip()
                    if month_or_year_re.match(role):
                        continue
                    bullet_text = m.group(3).strip()
                    bullets = [b.strip().lstrip('-•* ') for b in bullet_text.split('\n') if len(b.strip()) > 3]
                    is_intern = default_exp_type in ("internship", "training") or bool(re.search(r'\b(intern|internship|trainee|training|bootcamp)\b', f"{role} {comp}", re.IGNORECASE))
                    items.append(ExperienceItem(
                        job_title=role,
                        company=comp,
                        start_date=None,
                        is_current=False,
                        experience_type="internship" if is_intern else default_exp_type,
                        description=' '.join(bullets[:2]) if bullets else role,
                        key_achievements=bullets,
                        technologies_used=[t for t in found_tech if t in bullet_text.lower()][:6]
                    ))

            return items

        work_text = "\n\n".join(filter(None, [
            sections.get('PROFESSIONAL EXPERIENCE', ''),
            sections.get('WORK EXPERIENCE', ''),
            sections.get('EXPERIENCE', '')
        ]))
        intern_text = "\n\n".join(filter(None, [
            sections.get('INTERNSHIPS & TRAINING', ''),
            sections.get('TRAINING & INTERNSHIPS', ''),
            sections.get('TRAINING', '')
        ]))

        exp_items.extend(parse_experience_block(work_text, default_exp_type="full_time"))
        exp_items.extend(parse_experience_block(intern_text, default_exp_type="internship"))

        # 8. Calculate Real Years of Experience & Seniority (Zero Fabrication!)
        verified_full_time = calculate_tenure_from_experiences(exp_items, include_internships=False)
        verified_intern = calculate_internship_tenure(exp_items)

        years_exp = verified_full_time
        if years_exp == 0.0:
            # Check explicit non-training statements like "Experience: 3 years" or "with 4 years of experience"
            exp_stmt = re.search(
                r'(?:experience\s*:\s*|with\s+)(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b',
                normalized_text,
                re.IGNORECASE
            )
            if exp_stmt:
                val = float(exp_stmt.group(1))
                if 0.0 < val <= 35.0:
                    years_exp = val

        top_ctx = f"{candidate_headline} {' '.join(lines[:5])}"
        is_explicit_student_or_intern = bool(re.search(r'\b(student|undergraduate|fresh graduate|intern|trainee|aspiring)\b', top_ctx, re.IGNORECASE))
        is_explicit_junior = bool(re.search(r'\b(junior|jr\.?|entry[- ]level)\b', top_ctx, re.IGNORECASE))

        if years_exp >= 8.0 and not is_explicit_junior:
            seniority = "Lead / Staff"
        elif years_exp >= 5.0 and not is_explicit_junior:
            seniority = "Senior"
        elif years_exp >= 3.5 and "senior" in hl_lower:
            seniority = "Senior"
        elif years_exp >= 2.5 and not is_explicit_junior and not is_explicit_student_or_intern:
            seniority = "Mid-Level"
        elif is_explicit_student_or_intern and years_exp == 0.0 and not is_explicit_junior:
            seniority = "Entry-Level / Intern"
        else:
            seniority = "Junior"

        headline = candidate_headline if candidate_headline else f"{seniority} {primary_domain}"

        # 9. Projects Parsing (supports both multi-line blocks & inline "- Title: description")
        project_items: list[ProjectItem] = []
        proj_text = sections.get('PROJECTS') or sections.get('KEY PROJECTS') or ""
        if proj_text:
            # Check inline colon bullets first: "- RESTful Web API: Built a..."
            inline_bullets = re.findall(r'^[-•*]\s+([^:\n]{3,60}):\s+(.+)$', proj_text, re.MULTILINE)
            if inline_bullets and len(inline_bullets) >= 2:
                for p_title, p_desc in inline_bullets:
                    inferred = [t for t in found_tech if t in f"{p_title} {p_desc}".lower()]
                    project_items.append(ProjectItem(
                        title=p_title.strip(),
                        description=p_desc.strip(),
                        technologies=inferred
                    ))
            else:
                proj_blocks = re.split(r'\n(?=[A-Z][^\n]{2,80}\n\s*[-•*])', proj_text)
                for b in proj_blocks:
                    p_lines = [l.strip() for l in b.split('\n') if l.strip()]
                    if not p_lines:
                        continue
                    p_title = p_lines[0].lstrip('-•* ').strip()
                    p_bullets = [l.lstrip('-•* ').strip() for l in p_lines[1:] if len(l.strip()) > 3]
                    b_text = ' '.join(p_bullets).lower()
                    inferred = [t for t in found_tech if t in f"{p_title.lower()} {b_text}"]
                    project_items.append(ProjectItem(
                        title=p_title,
                        description=' '.join(p_bullets) if p_bullets else p_title,
                        technologies=inferred
                    ))

        # 10. Certifications & Languages Parsing
        cert_items: list[CertificationItem] = []
        cert_text = sections.get('CERTIFICATIONS') or sections.get('CERTIFICATES & ACTIVITIES') or sections.get('CERTIFICATIONS & LANGUAGES') or ""
        for cl in cert_text.split('\n'):
            clean_c = cl.strip().lstrip('-•* ').strip()
            if clean_c and not clean_c.lower().startswith('languages:'):
                parts = re.split(r'\s*[—–-]\s*', clean_c, maxsplit=1)
                cert_items.append(CertificationItem(
                    name=parts[0].strip(),
                    issuer=parts[1].strip() if len(parts) > 1 else ""
                ))

        lang_items: list[LanguageItem] = []
        lang_source = sections.get('LANGUAGES') or sections.get('CERTIFICATIONS & LANGUAGES') or ""
        lang_matches = re.findall(r'\b(Arabic|English|French|German|Spanish)\s*[—–\-:]\s*(Native|Fluent|Professional|Good|Intermediate|Basic)\b', lang_source, re.IGNORECASE)
        for lm_lang, lm_prof in lang_matches:
            lang_items.append(LanguageItem(language=lm_lang.title(), proficiency=lm_prof.title()))
        if not lang_items:
            lang_items = [
                LanguageItem(language="English", proficiency="Professional"),
                LanguageItem(language="Arabic", proficiency="Native")
            ]

        # Extract soft skills if section present
        soft_skills_list = ["Problem Solving", "Communication", "Team Collaboration", "Continuous Learning"]
        soft_sec = sections.get('SOFT SKILLS', '')
        if soft_sec:
            parsed_soft = [s.strip().lstrip('-•* ').strip() for s in soft_sec.split('\n') if len(s.strip()) > 2]
            if parsed_soft:
                soft_skills_list = parsed_soft[:10]

        # Construct comprehensive profile
        return ResumeProfile(
            personal_info=PersonalInfo(
                full_name=full_name,
                headline=headline,
                email=email,
                phone=phone,
                location=location,
                links=links
            ),
            professional_summary=prof_summary,
            primary_domain=primary_domain,
            seniority_level=seniority,
            total_years_experience=years_exp,
            internship_years=verified_intern,
            skills=SkillsCategorized(
                technical_skills=found_tech[:25],
                tools_and_platforms=[t for t in found_tech if t in ["git", "github", "docker", "kubernetes", "linux", "aws s3", "vs code", "power bi", "postman", "figma"]],
                soft_skills=soft_skills_list
            ),
            work_experience=exp_items,
            education=edu_items,
            projects=project_items,
            certifications=cert_items,
            languages=lang_items,
            extraction_metadata={
                "fallback_reason": reason,
                "is_fallback": True
            }
        )

    def _normalize_skills_and_meta(
        self,
        profile: ResumeProfile,
        meta: Dict[str, Any],
        used_provider: str,
        used_model: str,
        elapsed_sec: float
    ) -> ResumeProfile:
        """
        Creates deduplicated, ontology-canonicalized flat skills list,
        calculates verified tenure from work history dates, and enriches metadata.
        """
        # 1. Canonicalize Technical Skills & Tools via Skills Ontology
        all_skills = set()
        canonical_tech = []
        for s in profile.skills.technical_skills:
            clean = s.strip().lower()
            if clean:
                canonical = SkillOntology.canonicalize(clean)
                all_skills.add(canonical)
                canonical_tech.append(canonical)
        profile.skills.technical_skills = sorted(list(set(canonical_tech)))

        canonical_tools = []
        for s in profile.skills.tools_and_platforms:
            clean = s.strip().lower()
            if clean:
                canonical = SkillOntology.canonicalize(clean)
                all_skills.add(canonical)
                canonical_tools.append(canonical)
        profile.skills.tools_and_platforms = sorted(list(set(canonical_tools)))

        # Also expand candidate skills with high-confidence implied skills (e.g., PyTorch implies Python & Deep Learning)
        expanded_map = SkillOntology.expand_candidate_skills(list(all_skills))
        for implied_skill, confidence in expanded_map.items():
            if confidence >= 0.95:  # Only strict direct implications
                all_skills.add(implied_skill)

        profile.normalized_skills_flat = sorted(list(all_skills))

        # 2. Verified Date & Tenure Calculation (Full-time isolated from Internships)
        verified_tenure = calculate_tenure_from_experiences(profile.work_experience, include_internships=False)
        internship_tenure = calculate_internship_tenure(profile.work_experience)
        profile.internship_years = internship_tenure

        if verified_tenure > 0.0:
            if profile.total_years_experience <= 0.0 or abs(profile.total_years_experience - verified_tenure) >= 1.5:
                profile.total_years_experience = verified_tenure
        elif profile.work_experience and all(is_internship_or_training(e) for e in profile.work_experience):
            profile.total_years_experience = 0.0

        # 3. Calibrate Seniority Level from Verified Experience if needed (Respect explicit Junior / Trainee declarations)
        has_explicit_junior = bool(re.search(r'\b(junior|intern|fresh|entry|trainee|aspiring|student)\b', profile.personal_info.headline or "", re.IGNORECASE))
        if not has_explicit_junior:
            if profile.total_years_experience >= 8.0 and "Lead" not in profile.seniority_level and "Director" not in profile.seniority_level:
                profile.seniority_level = "Lead / Staff"
            elif 5.0 <= profile.total_years_experience < 8.0 and "Senior" not in profile.seniority_level:
                profile.seniority_level = "Senior"
            elif 2.5 <= profile.total_years_experience < 5.0 and profile.seniority_level in ["Entry-Level / Intern", "Junior"]:
                profile.seniority_level = "Mid-Level"

        # 4. Enrich metadata (reflect accurate fallback telemetry if LLM call failed)
        did_fallback = bool(profile.extraction_metadata.get("is_fallback", False))
        effective_provider = "heuristic_fallback" if did_fallback else used_provider
        effective_model = "regex_heuristic_v1" if did_fallback else (profile.extraction_metadata.get("resolved_model") or used_model)
        meta_dict = {
            "source_file": meta["filename"],
            "provider": effective_provider,
            "model": effective_model,
            "configured_provider": used_provider,
            "execution_time_seconds": elapsed_sec,
            "num_pages": meta["num_pages"],
            "char_count": meta["char_count"],
            "word_count": meta["word_count"],
            "is_live_ai": effective_provider in ["gemini", "openai", "ollama"] and not did_fallback,
            "verified_tenure_years": verified_tenure,
            "internship_years": internship_tenure
        }
        profile.extraction_metadata.update(meta_dict)
        return profile

    def extract_and_format_for_careerk(self, file_path: str, job_seeker_id: str) -> Dict[str, Any]:
        """
        End-to-End Extraction pipeline that outputs the exact schema
        contract expected by careerk NestJS backend (NlpParseCvResponse).
        """
        profile = self.extract_from_file(file_path)
        return profile.to_careerk_dict(job_seeker_id)
