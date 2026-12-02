"""
=============================================================================
src/matcher.py - Advanced Hybrid Job Matcher & SOTA Precision Reranker
=============================================================================

Purpose:
- Ranks and filters active job vacancies with high precision by combining:
  1. Domain Isolation Gating (strict boundary protection against cross-domain noise).
  2. Semantic Skill Graph Ontology with foundational must-have weighting.
  3. Dense Vector Similarity (TF-IDF Cosine Semantic Space).
  4. Reciprocal Rank Fusion (RRF, k=60) for optimal hybrid recall.
  5. Multi-Factor SOTA Precision Reranker to prioritize practical role execution.

Inputs / Outputs:
- Input: `ResumeProfile` object, optional geographic country filter, remote flag.
- Output: Ranked list of `CandidateJobSummary` objects reflecting true execution fit.

Dependencies:
- Calls: src/database.py, src/schemas.py, src/skills_ontology.py
- Imported in: src/api_server.py, app.py, run_agent.py
=============================================================================
"""

import os
import re
import sys
import json
from typing import List, Dict, Any, Optional, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

try:
    from fastembed import TextEmbedding
    FASTEMBED_AVAILABLE = True
except ImportError:
    TextEmbedding = None
    FASTEMBED_AVAILABLE = False

from src.schemas import ResumeProfile, CandidateJobSummary
from src.skills_ontology import SkillOntology


class JobMatcher:
    """Enterprise-grade Hybrid Job Matcher combining Domain Isolation, Skill Ontology, and Dense Vector Similarity."""

    # Domain Positive Patterns (Word Boundary Protected)
    DOMAIN_POSITIVE_PATTERNS = {
        "ai / machine learning": re.compile(
            r'\b(ai|artificial intelligence|machine learning|deep learning|data scientist|data science|nlp|computer vision|llm|genai|generative ai|mlops|ml engineer|machine learning engineer)\b',
            re.IGNORECASE
        ),
        "data science": re.compile(
            r'\b(data scientist|data science|data analyst|machine learning|analytics engineer|bi developer)\b',
            re.IGNORECASE
        ),
        "data engineering": re.compile(
            r'\b(data engineer|etl|elt|big data|spark|hadoop|airflow|kafka|data pipeline|snowflake|dbt|data warehouse|data modeling|sql developer|analytics engineer)\b',
            re.IGNORECASE
        ),
        "backend engineering": re.compile(
            r'\b(backend|back-end|python developer|django|fastapi|golang|go developer|java developer|spring boot|api engineer|c#|\.net|asp\.net|node\.js|express|nestjs|php|laravel)\b',
            re.IGNORECASE
        ),
        "frontend engineering": re.compile(
            r'\b(frontend|front-end|react|react\.js|vue|vue\.js|angular|javascript developer|typescript developer|next\.js)\b',
            re.IGNORECASE
        ),
        "full stack engineering": re.compile(
            r'\b(full stack|fullstack|software engineer|web developer|full-stack)\b',
            re.IGNORECASE
        ),
        "devops / cloud engineering": re.compile(
            r'\b(devops|cloud engineer|sre|site reliability|kubernetes|infrastructure|platform engineer|aws engineer|azure engineer)\b',
            re.IGNORECASE
        ),
        "mobile development": re.compile(
            r'\b(mobile|android|ios|flutter|dart|react native|swift|kotlin)\b',
            re.IGNORECASE
        ),
        "qa / software testing": re.compile(
            r'\b(qa|quality assurance|software tester|test engineer|automation engineer|sdet|selenium|cypress|playwright|manual testing)\b',
            re.IGNORECASE
        ),
        "cybersecurity": re.compile(
            r'\b(cybersecurity|cyber security|security engineer|penetration tester|soc analyst|information security|infosec|appsec)\b',
            re.IGNORECASE
        ),
        "ui/ux design": re.compile(
            r'\b(ui/ux|ux/ui|product designer|ui designer|ux designer|figma)\b',
            re.IGNORECASE
        ),
        "embedded systems": re.compile(
            r'\b(embedded|firmware|rtos|stm32|autosar|microcontroller)\b',
            re.IGNORECASE
        )
    }

    # Negative patterns to avoid cross-domain false positives
    COMMON_NON_TECH_NEGATIVE = r'sales|marketing|recruiter|hr manager|accountant|customer support|business development'
    DOMAIN_NEGATIVE_PATTERNS = {
        "ai / machine learning": re.compile(
            rf'\b(java backend|php developer|wordpress|{COMMON_NON_TECH_NEGATIVE}|frontend developer|react developer|angular developer|flutter developer)\b',
            re.IGNORECASE
        ),
        "data engineering": re.compile(
            rf'\b(wordpress|{COMMON_NON_TECH_NEGATIVE}|frontend developer|flutter developer|ui/ux)\b',
            re.IGNORECASE
        ),
        "frontend engineering": re.compile(
            rf'\b(backend developer|data scientist|devops engineer|embedded|hardware|{COMMON_NON_TECH_NEGATIVE})\b',
            re.IGNORECASE
        ),
        "backend engineering": re.compile(
            rf'\b(frontend developer|react developer|ui designer|data scientist|flutter developer|{COMMON_NON_TECH_NEGATIVE})\b',
            re.IGNORECASE
        ),
        "mobile development": re.compile(
            rf'\b(data scientist|devops engineer|embedded|wordpress|{COMMON_NON_TECH_NEGATIVE})\b',
            re.IGNORECASE
        ),
        "qa / software testing": re.compile(
            rf'\b(wordpress|{COMMON_NON_TECH_NEGATIVE}|ui designer|graphic designer)\b',
            re.IGNORECASE
        ),
        "cybersecurity": re.compile(
            rf'\b(wordpress|frontend developer|flutter developer|{COMMON_NON_TECH_NEGATIVE})\b',
            re.IGNORECASE
        )
    }

    FOREIGN_LANGUAGE_PATTERN = re.compile(
        r'(?:\(m/w/d\)|\(w/m/d\)|\(m/f/d\)|\b(?:kenntnisse|entwickler|berufserfahrung|wir suchen|mitarbeiter|tätigkeit|développeur|expérience|nous recherchons|poste basé)\b)',
        re.IGNORECASE
    )

    def __init__(self, base_data_dir: Optional[str] = None):
        if not base_data_dir:
            ai_proj_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            base_data_dir = os.path.join(ai_proj_root, "data", "processed")
        self.base_data_dir = base_data_dir
        self.by_country_dir = os.path.join(base_data_dir, "by_country")
        self.default_dataset_path = os.path.join(base_data_dir, "jobs_dataset.json")
        self.db_path = os.path.join(base_data_dir, "jobs.db")
        self.embeddings_path = os.path.join(base_data_dir, "job_embeddings.npz")
        self._db = None
        self._embed_model = None
        self._job_embedding_map: Optional[Dict[str, np.ndarray]] = None

    def _ensure_neural_index(self):
        """Lazily loads FastEmbed all-MiniLM-L6-v2 and precomputed job vector index."""
        if self._job_embedding_map is None and os.path.exists(self.embeddings_path):
            try:
                data = np.load(self.embeddings_path, allow_pickle=False)
                jids = data["job_ids"]
                vecs = data["embeddings"]
                self._job_embedding_map = {str(jid): vecs[i] for i, jid in enumerate(jids)}
            except Exception as e:
                print(f"⚠️ Could not load precomputed embeddings: {e}")
                self._job_embedding_map = {}

        if self._embed_model is None and FASTEMBED_AVAILABLE and self._job_embedding_map:
            try:
                self._embed_model = TextEmbedding(model_name="sentence-transformers/all-MiniLM-L6-v2")
            except Exception as e:
                print(f"⚠️ Could not initialize FastEmbed model: {e}")
                self._embed_model = False

    @property
    def db(self):
        """Lazy-loaded database connection."""
        if self._db is None and os.path.exists(self.db_path):
            try:
                from src.database import JobsDatabase
                self._db = JobsDatabase(self.db_path)
            except Exception as e:
                print(f"⚠️ Could not initialize database, falling back to JSON: {e}")
                self._db = None
        return self._db

    def resolve_dataset_path(self, country: Optional[str] = None, remote_only: bool = False) -> str:
        """Determines the exact partition file to query based on geography/remote preferences."""
        if remote_only:
            remote_path = os.path.join(self.by_country_dir, "jobs_all_remote.json")
            if os.path.exists(remote_path):
                return remote_path

        if country:
            c = country.lower().strip()
            alias_map = {
                "egypt": "jobs_egypt.json", "cairo": "jobs_egypt.json", "alexandria": "jobs_egypt.json",
                "saudi": "jobs_saudi_arabia.json", "saudi arabia": "jobs_saudi_arabia.json", "ksa": "jobs_saudi_arabia.json", "riyadh": "jobs_saudi_arabia.json",
                "uae": "jobs_uae.json", "dubai": "jobs_uae.json", "emirates": "jobs_uae.json",
                "gulf": "jobs_gulf_region.json", "khaleej": "jobs_gulf_region.json",
                "germany": "jobs_germany.json", "berlin": "jobs_germany.json", "munich": "jobs_germany.json",
                "uk": "jobs_united_kingdom.json", "united kingdom": "jobs_united_kingdom.json", "london": "jobs_united_kingdom.json",
                "france": "jobs_france.json", "paris": "jobs_france.json",
                "usa": "jobs_usa.json", "us": "jobs_usa.json", "united states": "jobs_usa.json",
                "netherlands": "jobs_netherlands.json", "holland": "jobs_netherlands.json", "amsterdam": "jobs_netherlands.json",
                "switzerland": "jobs_switzerland.json", "zurich": "jobs_switzerland.json",
                "global_remote": "jobs_global_remote.json", "remote": "jobs_all_remote.json"
            }
            fname = alias_map.get(c, f"jobs_{c}.json")
            cand_path = os.path.join(self.by_country_dir, fname)
            if os.path.exists(cand_path):
                return cand_path

        return self.default_dataset_path

    def load_jobs(self, dataset_path: Optional[str] = None, country: Optional[str] = None, remote_only: bool = False) -> List[Dict[str, Any]]:
        """
        Loads job records. Prefers SQLite database for performance,
        falls back to JSON file if DB is not available.
        """
        if self.db:
            try:
                return self.db.get_jobs_for_matching(country=country, remote_only=remote_only)
            except Exception as e:
                print(f"⚠️ Error querying SQLite database, falling back to JSON: {e}")

        # JSON Fallback
        if not dataset_path:
            dataset_path = self.resolve_dataset_path(country=country, remote_only=remote_only)

        if not os.path.exists(dataset_path):
            return []
        try:
            with open(dataset_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception as e:
            print(f"⚠️ Error reading dataset from {dataset_path}: {e}")
            return []

    @staticmethod
    def clean_title_for_matching(raw_title: str) -> str:
        """Removes trailing location names (like ', Cairo, Egypt') from job title."""
        if not raw_title:
            return ""
        cleaned = re.sub(r'[,\|\-–]\s*(Cairo|Egypt|Remote|Germany|Berlin|London|USA|UAE|Dubai|Saudi Arabia|KSA|Riyadh).*$', '', raw_title, flags=re.IGNORECASE)
        return cleaned.strip()

    def retrieve_candidates(
        self,
        profile: ResumeProfile,
        top_k: int = 8,
        country: Optional[str] = None,
        remote_only: bool = False
    ) -> List[CandidateJobSummary]:
        """
        Executes Advanced Hybrid Retrieval:
        1. Domain Isolation Gating (Regex Word Boundaries).
        2. Skill Graph Ontology Matching (Synergy & Partial Credit).
        3. Semantic Vector Similarity (TF-IDF Cosine Similarity).
        4. Reciprocal Rank Fusion (RRF) to merge Sparse & Dense rankings.
        """
        jobs = self.load_jobs(country=country, remote_only=remote_only)
        if not jobs:
            return []

        cand_domain = profile.primary_domain.lower()
        cand_skills = list(profile.normalized_skills_flat)
        cand_years = float(profile.total_years_experience or 0.0)

        pos_pattern = self.DOMAIN_POSITIVE_PATTERNS.get(
            cand_domain,
            re.compile(r'\b(software engineer|developer|engineer)\b', re.IGNORECASE)
        )
        neg_pattern = self.DOMAIN_NEGATIVE_PATTERNS.get(cand_domain)

        # Detect candidate spoken languages & home location for smart filtering
        cand_langs = {l.language.strip().lower() for l in (profile.languages or []) if getattr(l, "language", "")}
        allows_german = "german" in cand_langs
        allows_french = "french" in cand_langs

        cand_loc_lower = (profile.personal_info.location or "").lower()
        target_home_country = None
        if any(k in cand_loc_lower for k in ("egypt", "cairo", "alexandria", "qalyubia", "giza", "mansoura")):
            target_home_country = "Egypt"
        elif any(k in cand_loc_lower for k in ("saudi", "ksa", "riyadh", "jeddah")):
            target_home_country = "Saudi_Arabia"
        elif any(k in cand_loc_lower for k in ("uae", "dubai", "abu dhabi", "emirates")):
            target_home_country = "UAE"

        # -------------------------------------------------------------
        # Step 1: Pre-Filter Candidates through Domain & Language Gating
        # -------------------------------------------------------------
        gated_jobs: List[Tuple[int, Dict[str, Any], str, str, List[str], str]] = []
        searchable_skill_terms = (
            set(SkillOntology.CANONICAL_ALIASES.keys())
            | set(SkillOntology.CANONICAL_ALIASES.values())
            | set(SkillOntology.CORE_FOUNDATIONAL_SKILLS)
        )

        for idx, job in enumerate(jobs):
            raw_title = job.get("title") or job.get("job_title") or "Software Engineer"
            clean_title = self.clean_title_for_matching(raw_title)
            desc = job.get("cleaned_description") or job.get("description") or ""
            req_skills = job.get("required_skills") or job.get("skills") or []

            # Language Filter: skip German / French listings unless candidate speaks those languages
            lang_sample = f"{raw_title} {desc[:400]}"
            if self.FOREIGN_LANGUAGE_PATTERN.search(lang_sample):
                if not (allows_german or allows_french):
                    continue

            # Check positive pattern in clean title or initial description
            is_title_match = bool(pos_pattern.search(clean_title))
            is_desc_match = bool(pos_pattern.search(desc[:600]))

            # Check negative pattern
            has_negative = bool(neg_pattern.search(clean_title)) if neg_pattern else False
            if has_negative and not is_title_match:
                continue

            # Must exhibit basic domain relevance
            if not is_title_match and not is_desc_match:
                continue

            gated_jobs.append((idx, job, raw_title, clean_title, req_skills, desc))

        # Smart Skill-Verified Soft Fallback (NEVER blind/random jobs[:top_k * 2]!)
        if len(gated_jobs) < top_k and jobs and cand_skills:
            seen_ids = {id_tuple[0] for id_tuple in gated_jobs}
            cand_skill_set = {SkillOntology.canonicalize(s) for s in cand_skills}
            for idx, job in enumerate(jobs):
                if idx in seen_ids:
                    continue
                raw_title = job.get("title") or job.get("job_title") or "Software Engineer"
                clean_title = self.clean_title_for_matching(raw_title)
                desc = job.get("cleaned_description") or job.get("description") or ""
                if self.FOREIGN_LANGUAGE_PATTERN.search(f"{raw_title} {desc[:300]}") and not (allows_german or allows_french):
                    continue
                if neg_pattern and neg_pattern.search(clean_title):
                    continue
                req_skills = job.get("required_skills") or job.get("skills") or []
                req_set = {SkillOntology.canonicalize(str(s)) for s in req_skills}
                if len(cand_skill_set & req_set) >= 2:
                    gated_jobs.append((idx, job, raw_title, clean_title, req_skills, desc))
                if len(gated_jobs) >= top_k:
                    break

        # -------------------------------------------------------------
        # Step 2: Skill Ontology Synergy & Practical Capability Scoring
        # -------------------------------------------------------------
        skill_ranked_list: List[Tuple[float, int, CandidateJobSummary, Dict[str, Any]]] = []
        doc_texts: List[str] = []

        for original_idx, job, raw_title, clean_title, req_skills, desc in gated_jobs:
            # If job has no extracted skills in DB, dynamically extract canonical skills from job description
            if not req_skills and desc:
                desc_lower = desc.lower()
                found_req = []
                for alias in searchable_skill_terms:
                    if len(alias) >= 2:
                        if alias.startswith('.'):
                            pat = r'(?:^|[\s,/\(])' + re.escape(alias) + r'(?:\b|(?=[\s,/\)]))'
                        elif alias in ('c++', 'c#'):
                            pat = r'(?:^|[\s,/\(])' + re.escape(alias) + r'(?:$|[\s,/\).])'
                        else:
                            pat = r'\b' + re.escape(alias) + r'\b'
                        if re.search(pat, desc_lower):
                            found_req.append(SkillOntology.canonicalize(alias))
                req_skills = list(dict.fromkeys(found_req))[:12]

            title_lower = clean_title.lower()
            is_title_match = bool(pos_pattern.search(clean_title))

            # Domain relevance score
            domain_score = 120.0 if is_title_match else 60.0

            # Seniority alignment adjustment in candidate retrieval
            job_exp_level = (job.get("experience_level") or "").lower()
            is_job_lead = bool(re.search(r'\b(vp|vice president|chief|director|head of|lead|principal|architect|staff)\b', title_lower))
            is_job_senior = bool(re.search(r'\b(senior|sr\.?)\b', title_lower)) or ("senior" in job_exp_level)
            is_job_junior = (
                bool(re.search(r'\b(junior|jr\.?|entry|intern|fresh|associate|trainee)\b', title_lower))
                or any(k in job_exp_level for k in ("junior", "entry", "intern"))
            )

            seniority_adj = 0.0
            is_cand_junior = (cand_years <= 2.5) or any(k in (profile.seniority_level or "").lower() for k in ("junior", "entry", "intern"))

            if is_job_lead:
                if is_cand_junior:
                    seniority_adj = -120.0
                elif cand_years < 5.0:
                    seniority_adj = -60.0
            elif is_job_senior:
                if is_cand_junior:
                    seniority_adj = -90.0
                elif cand_years >= 4.0:
                    seniority_adj = +25.0
            elif is_job_junior:
                if is_cand_junior:
                    seniority_adj = +80.0
                elif cand_years > 5.0:
                    seniority_adj = -30.0

            # Geographic / Remote Priority Boost
            geo_adj = 0.0
            job_norm_country = job.get("normalized_country") or ""
            is_remote_job = bool(job.get("is_remote"))
            if target_home_country:
                if job_norm_country == target_home_country:
                    geo_adj = +45.0
                elif target_home_country == "Egypt" and job_norm_country in ("Saudi_Arabia", "UAE"):
                    geo_adj = +20.0
                elif is_remote_job and not re.search(r'\b(us only|u\.s\. citizen|eu work permit|uk right to work)\b', desc.lower()):
                    geo_adj = +20.0

            # Freshness boost for dated recent postings
            posted_at = str(job.get("posted_at") or "").strip()
            freshness_adj = 10.0 if posted_at.startswith("2026-") else (-10.0 if not posted_at else 0.0)

            # Skill Ontology Evaluation (with Core Foundational Skills weighting)
            synergy_res = SkillOntology.evaluate_skill_synergy(cand_skills, req_skills)
            synergy_score = synergy_res["synergy_score"]
            matched_skills = synergy_res["matched_skills"]

            # Practical capability composite score (with richness bonus for comprehensive job postings)
            richness_adj = 25.0 if len(desc) > 300 else -40.0
            capability_score = domain_score + seniority_adj + geo_adj + freshness_adj + (synergy_score * 1.5) + richness_adj

            # Build CandidateJobSummary with true job required skills
            company = job.get("company") or "Technology Co."
            location = job.get("location") or "Remote"
            url = job.get("source_url") or job.get("apply_url") or job.get("url") or "https://www.linkedin.com/jobs"

            # Use actual required skills for clarity, fallback to matched or top stack
            display_skills = [str(s) for s in req_skills[:10]] if req_skills else (matched_skills if matched_skills else cand_skills[:5])

            job_summary = CandidateJobSummary(
                job_id=str(job.get("job_id") or job.get("id") or original_idx + 1),
                job_title=raw_title,
                company=company,
                location=location,
                source_url=url,
                experience_level=job.get("experience_level", "Mid-Level"),
                required_skills=display_skills,
                description_snippet=desc[:500].strip()
            )

            # Keep tracking data for stage 2 reranker
            meta_tuple = {
                "synergy_score": synergy_score,
                "domain_match": is_title_match,
                "seniority_adj": seniority_adj,
                "geo_adj": geo_adj,
                "matched_skills": matched_skills
            }
            skill_ranked_list.append((capability_score, len(doc_texts), job_summary, meta_tuple))
            # Text for vector similarity
            doc_texts.append(f"{raw_title} {' '.join(display_skills)} {desc[:600]}")

        # -------------------------------------------------------------
        # Step 3: Semantic Dense Vector Similarity
        #         (all-MiniLM-L6-v2 Neural Embeddings + TF-IDF Hybrid)
        # -------------------------------------------------------------
        dense_ranked_indices: List[Tuple[float, int]] = []
        similarity_map: Dict[int, float] = {}
        if doc_texts:
            candidate_text = f"{profile.primary_domain} ({profile.seniority_level}). Skills: {' '.join(cand_skills)}. {profile.professional_summary or ''}"

            # Compute TF-IDF baseline similarity
            tfidf_sims = np.zeros(len(doc_texts), dtype=np.float32)
            try:
                corpus = [candidate_text] + doc_texts
                vectorizer = TfidfVectorizer(max_features=4000, stop_words="english", ngram_range=(1, 2))
                tfidf_matrix = vectorizer.fit_transform(corpus)
                tfidf_sims = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:])[0]
            except Exception:
                tfidf_sims = np.array([1.0 - (i * 0.01) for i in range(len(doc_texts))], dtype=np.float32)

            # Compute true Neural Cosine Similarity using cached all-MiniLM-L6-v2 ONNX vectors
            # For any newly scraped jobs missing from .npz, embed them on-the-fly so scoring scales remain consistent.
            neural_sims = np.zeros(len(doc_texts), dtype=np.float32)
            has_neural = False
            self._ensure_neural_index()
            if self._embed_model and self._embed_model is not False:
                try:
                    missing_indices = [
                        doc_idx for doc_idx in range(len(doc_texts))
                        if skill_ranked_list[doc_idx][2].job_id not in self._job_embedding_map
                    ]
                    if missing_indices:
                        missing_texts = [doc_texts[i] for i in missing_indices]
                        new_vecs = list(self._embed_model.embed(missing_texts, batch_size=32))
                        for i, raw_v in zip(missing_indices, new_vecs):
                            v = np.asarray(raw_v, dtype=np.float32)
                            vn = np.linalg.norm(v)
                            if vn > 0:
                                v = v / vn
                            self._job_embedding_map[skill_ranked_list[i][2].job_id] = v

                    if self._job_embedding_map:
                        q_vec = next(self._embed_model.embed([candidate_text]))
                        q_vec = np.asarray(q_vec, dtype=np.float32)
                        q_norm = np.linalg.norm(q_vec)
                        if q_norm > 0:
                            q_vec = q_vec / q_norm

                        for doc_idx in range(len(doc_texts)):
                            jid = skill_ranked_list[doc_idx][2].job_id
                            j_vec = self._job_embedding_map.get(jid)
                            if j_vec is not None:
                                neural_sims[doc_idx] = max(0.0, float(np.dot(q_vec, j_vec)))
                        has_neural = True
                except Exception:
                    has_neural = False

            for doc_idx in range(len(doc_texts)):
                if has_neural and neural_sims[doc_idx] > 0.0:
                    blended = 0.70 * float(neural_sims[doc_idx]) + 0.30 * float(tfidf_sims[doc_idx])
                else:
                    blended = float(tfidf_sims[doc_idx])
                dense_ranked_indices.append((blended, doc_idx))
                similarity_map[doc_idx] = blended
        else:
            dense_ranked_indices = []

        # -------------------------------------------------------------
        # Step 4: Reciprocal Rank Fusion (RRF) - Recall Stage
        # -------------------------------------------------------------
        # Rank by skill synergy
        skill_ranked_list.sort(key=lambda x: x[0], reverse=True)
        # Rank by dense similarity
        dense_ranked_indices.sort(key=lambda x: x[0], reverse=True)

        k_rrf = 60.0
        rrf_scores: Dict[int, float] = {}

        for rank_1, (_, doc_idx, _, _) in enumerate(skill_ranked_list):
            rrf_scores[doc_idx] = rrf_scores.get(doc_idx, 0.0) + (1.0 / (k_rrf + rank_1 + 1))

        for rank_2, (_, doc_idx) in enumerate(dense_ranked_indices):
            rrf_scores[doc_idx] = rrf_scores.get(doc_idx, 0.0) + (1.0 / (k_rrf + rank_2 + 1))

        doc_to_item = {doc_idx: (summary, meta) for _, doc_idx, summary, meta in skill_ranked_list}
        sorted_rrf = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)

        # -------------------------------------------------------------
        # Step 5: Multi-Factor Semantic Reranker - Precision Stage
        # -------------------------------------------------------------
        pool_size = max(top_k * 3, 20)
        top_pool_indices = [doc_idx for doc_idx, _ in sorted_rrf[:pool_size] if doc_idx in doc_to_item]

        reranked_candidates = []
        for doc_idx in top_pool_indices:
            summary, meta = doc_to_item[doc_idx]
            synergy = meta["synergy_score"] / 100.0  # 0.0 to 1.0
            domain_bonus = 1.0 if meta["domain_match"] else 0.5
            vector_sim = similarity_map.get(doc_idx, 0.0)

            # Seniority & geo bonuses normalized
            raw_adj = meta["seniority_adj"]
            seniority_factor = 0.30 if raw_adj > 30 else (-0.60 if raw_adj < -50 else 0.0)
            geo_factor = min(0.18, meta.get("geo_adj", 0.0) / 250.0)
            desc_rich = 0.15 if len(summary.description_snippet) > 200 else -0.30

            # Final Rerank Precision Formula (SOTA Multi-Factor)
            precision_score = (
                0.40 * synergy +
                0.30 * domain_bonus +
                0.15 * min(1.0, max(0.0, vector_sim)) +
                seniority_factor +
                geo_factor +
                desc_rich
            )
            reranked_candidates.append((precision_score, summary))

        reranked_candidates.sort(key=lambda x: x[0], reverse=True)
        return [summary for _, summary in reranked_candidates[:top_k]]
