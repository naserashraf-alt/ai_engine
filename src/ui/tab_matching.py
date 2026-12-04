"""
=============================================================================
src/ui/tab_matching.py - Tab 1: AI Career Matching & Strategic Advisory UI
=============================================================================
"""

import os
import re
import json
import time
from pathlib import Path
import streamlit as st

from src.ai_extractor import AIExtractor
from src.agent_advisor import CareerAdvisorAgent
from src.schemas import ResumeProfile, CareerAgentReport
from src.export_manager import ExportManager
from src.ats_scorer import ATSCompatibilityScorer
from src.github_verifier import GitHubProofOfWorkVerifier


def render_matching_tab(
    run_btn: bool,
    target_pdf_path: str,
    chosen_country: str,
    chosen_remote: bool,
    top_n_jobs: int,
    ai_provider: str,
    selected_model: str,
    get_matcher,
    get_db_instance,
):
    """Renders Tab 1: CV extraction pipeline, ATS audit, GitHub PoW, jobs, XYZ & roadmap."""
    if run_btn:
        if not target_pdf_path or not os.path.exists(target_pdf_path):
            st.error("⚠️ Invalid Resume Selection: Please choose a valid PDF or DOCX file to commence analysis.")
        else:
            with st.spinner("🤖 [1/3] Extracting structured candidate profile via AI Extractor..."):
                start_time = time.time()
                extractor = AIExtractor(provider=ai_provider, model=selected_model)
                profile = extractor.extract_from_pdf(target_pdf_path)

            with st.spinner("🔍 [2/3] Performing high-precision neural + skill-graph retrieval across active roles..."):
                matcher = get_matcher()
                candidate_jobs = matcher.retrieve_candidates(
                    profile,
                    top_k=top_n_jobs * 2,
                    country=chosen_country,
                    remote_only=chosen_remote,
                )

            with st.spinner(f"🧠 [3/3] Orchestrating Frontier AI Agent ({selected_model}) for Seniority Alignment & Gap Evaluation..."):
                agent = CareerAdvisorAgent(provider=ai_provider, model=selected_model)
                report = agent.evaluate_and_advise(profile, candidate_jobs, top_n=top_n_jobs)
                elapsed_total = round(time.time() - start_time, 2)

            st.session_state["last_profile"] = profile
            st.session_state["last_report"] = report
            st.session_state["elapsed"] = elapsed_total
            st.session_state["cv_name"] = os.path.basename(target_pdf_path)

            try:
                db_inst = get_db_instance()
                db_inst.save_report(
                    report.model_dump(),
                    candidate_profile=profile.model_dump(),
                    source_cv=os.path.basename(target_pdf_path) if target_pdf_path else "Uploaded Resume",
                )
            except Exception as e:
                print(f"⚠️ Note: SQLite auto-save checkpoint notice: {e}")

    if "last_profile" in st.session_state and "last_report" in st.session_state:
        profile: ResumeProfile = st.session_state["last_profile"]
        report: CareerAgentReport = st.session_state["last_report"]
        elapsed = st.session_state.get("elapsed", 0.0)
        cv_name = st.session_state.get("cv_name", "Resume.pdf")

        p = profile.personal_info
        meta = profile.extraction_metadata

        live_engine = "🟢 Live Frontier LLM" if meta.get("is_live_ai") else "🟡 Smart Heuristic Core"
        st.markdown(f"""
        <div style="background: rgba(30, 41, 59, 0.6); border: 1px solid #334155; border-radius: 8px; padding: 10px 16px; margin-bottom: 20px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap;">
            <div>
                ⚡ Analysis completed in <strong>{elapsed}s</strong> &nbsp;|&nbsp;
                Orchestrator: <strong>{meta.get('provider', 'gemini').upper()}</strong> (<code>{meta.get('model', 'default')}</code>)
            </div>
            <div>
                Engine Telemetry: <strong>{live_engine}</strong>
            </div>
        </div>
        """, unsafe_allow_html=True)

        with st.container():
            st.markdown(f"### 👤 Candidate Dossier: {p.full_name or 'Candidate'}")
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Classified Domain", profile.primary_domain)
            col2.metric("Seniority Level", profile.seniority_level)
            col3.metric("Verified Experience", f"{profile.total_years_experience} Yrs")
            col4.metric("Indexed Skills", len(profile.normalized_skills_flat))

            contact_items = []
            if p.email:
                contact_items.append(f"📧 **Email:** `{p.email}`")
            if p.phone:
                contact_items.append(f"📱 **Phone:** `{p.phone}`")
            if p.location:
                contact_items.append(f"📍 **Location:** {p.location}")
            if p.links:
                for k, v in p.links.items():
                    contact_items.append(f"🔗 **{k.capitalize()}:** [{v}]({v})")
            if contact_items:
                st.markdown(" • ".join(contact_items))

            if profile.professional_summary:
                st.caption(f"📝 *\"{profile.professional_summary}\"*")

            st.markdown("##### 🛠️ Verified Technical Competencies")
            skills_html = "".join([f'<span class="skill-tag">{s}</span>' for s in profile.normalized_skills_flat[:36]])
            st.markdown(skills_html, unsafe_allow_html=True)
            st.markdown("<br>", unsafe_allow_html=True)

            prof_tab1, prof_tab2, prof_tab3 = st.tabs([
                "🚀 Portfolio & Architecture Projects",
                "💼 Work Experience & Training",
                "🎓 Academic Education",
            ])

            with prof_tab1:
                if profile.projects:
                    for proj in profile.projects:
                        tech_badges = "".join([f'<span class="skill-tag skill-matched">{t}</span>' for t in proj.technologies])
                        st.markdown(f"""
                        <div style="background: rgba(15, 23, 42, 0.6); border: 1px solid rgba(56, 189, 248, 0.2); border-radius: 10px; padding: 14px 18px; margin-bottom: 10px;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                <strong style="color: #38BDF8; font-size: 1.05rem;">📦 {proj.title}</strong>
                            </div>
                            <p style="color: #CBD5E1; font-size: 0.92rem; margin-bottom: 8px; line-height: 1.6;">{proj.description}</p>
                            <div>{tech_badges}</div>
                        </div>
                        """, unsafe_allow_html=True)
                else:
                    st.caption("No dedicated project section extracted.")

            with prof_tab2:
                if profile.work_experience:
                    for exp in profile.work_experience:
                        dates_str = f" • 📅 {exp.start_date}" if exp.start_date else ""
                        st.markdown(f"""
                        <div style="background: rgba(15, 23, 42, 0.6); border: 1px solid rgba(99, 102, 241, 0.2); border-radius: 10px; padding: 14px 18px; margin-bottom: 10px;">
                            <strong style="color: #818CF8; font-size: 1.05rem;">💼 {exp.job_title}</strong> &nbsp;•&nbsp; <span style="color: #E2E8F0;">{exp.company}</span>{dates_str}
                            <p style="color: #94A3B8; font-size: 0.92rem; margin-top: 6px; line-height: 1.5;">{exp.description}</p>
                        </div>
                        """, unsafe_allow_html=True)
                else:
                    st.caption("No direct work experience entries extracted.")

            with prof_tab3:
                if profile.education:
                    for edu in profile.education:
                        st.markdown(f"""
                        <div style="background: rgba(15, 23, 42, 0.6); border: 1px solid rgba(16, 185, 129, 0.2); border-radius: 10px; padding: 14px 18px; margin-bottom: 10px;">
                            <strong style="color: #34D399; font-size: 1.05rem;">🎓 {edu.degree}</strong>
                            <p style="color: #E2E8F0; margin: 4px 0 0 0; font-size: 0.95rem;">🏛️ {edu.institution or 'Accredited Institution'}</p>
                        </div>
                        """, unsafe_allow_html=True)
                else:
                    st.caption("No university degree specified.")

        st.markdown("<br>", unsafe_allow_html=True)

        ats_res = ATSCompatibilityScorer.evaluate(profile)
        github_url = None
        if p.links:
            for k, v in p.links.items():
                if "github" in k.lower() or "github.com" in v.lower():
                    github_url = v
                    break

        st.markdown("### 🛡️ ATS Compatibility & Empirical Proof-of-Work")
        ats_col, gh_col = st.columns([1.1, 0.9])

        with ats_col:
            st.markdown(f"""
            <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(56, 189, 248, 0.3); border-radius: 12px; padding: 18px 22px; height: 100%;">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
                    <span style="font-size: 1.15rem; font-weight: 700; color: #F8FAFC;">📋 ATS Compliance Audit</span>
                    <span style="background: rgba(56, 189, 248, 0.15); color: #38BDF8; font-weight: 700; font-size: 1.05rem; padding: 4px 12px; border-radius: 20px; border: 1px solid rgba(56, 189, 248, 0.4);">
                        Grade: {ats_res.grade} ({ats_res.overall_score:.1f}%)
                    </span>
                </div>
                <p style="color: #94A3B8; font-size: 0.92rem; margin-bottom: 14px;">{ats_res.verdict}</p>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 14px;">
                    <div style="background: rgba(30, 41, 59, 0.5); padding: 8px 12px; border-radius: 6px;">
                        <span style="color: #64748B; font-size: 0.8rem;">Section Structure:</span>
                        <strong style="float: right; color: #38BDF8;">{ats_res.breakdown.section_structure_score:.0f}%</strong>
                    </div>
                    <div style="background: rgba(30, 41, 59, 0.5); padding: 8px 12px; border-radius: 6px;">
                        <span style="color: #64748B; font-size: 0.8rem;">Quantifiable Impact:</span>
                        <strong style="float: right; color: #38BDF8;">{ats_res.breakdown.quantifiable_impact_score:.0f}%</strong>
                    </div>
                    <div style="background: rgba(30, 41, 59, 0.5); padding: 8px 12px; border-radius: 6px;">
                        <span style="color: #64748B; font-size: 0.8rem;">Skill Density:</span>
                        <strong style="float: right; color: #38BDF8;">{ats_res.breakdown.skill_density_score:.0f}%</strong>
                    </div>
                    <div style="background: rgba(30, 41, 59, 0.5); padding: 8px 12px; border-radius: 6px;">
                        <span style="color: #64748B; font-size: 0.8rem;">Digital Presence:</span>
                        <strong style="float: right; color: #38BDF8;">{ats_res.breakdown.contact_online_presence_score:.0f}%</strong>
                    </div>
                </div>
            </div>
            """, unsafe_allow_html=True)
            if ats_res.improvements:
                with st.expander("🔍 View ATS Optimization Recommendations"):
                    for imp in ats_res.improvements:
                        st.markdown(f"• {imp}")

        with gh_col:
            if github_url:
                import asyncio
                from concurrent.futures import ThreadPoolExecutor

                coro = GitHubProofOfWorkVerifier.verify_candidate(
                    github_url,
                    claimed_skills=profile.normalized_skills_flat,
                )
                try:
                    asyncio.get_running_loop()
                    with ThreadPoolExecutor(max_workers=1) as _ex:
                        gh_report = _ex.submit(asyncio.run, coro).result()
                except RuntimeError:
                    gh_report = asyncio.run(coro)
                status_color = "#34D399" if gh_report.is_valid_user else "#F59E0B"
                languages_html = (
                    ' '.join([f'<span class="skill-tag" style="background: rgba(52, 211, 153, 0.15); color: #34D399; border-color: rgba(52, 211, 153, 0.3);">{lang}</span>' for lang in gh_report.verified_languages])
                    if gh_report.verified_languages
                    else '<span style="color:#94A3B8; font-size:0.85rem;">No public code repositories indexed</span>'
                )
                st.markdown(f"""
                <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(52, 211, 153, 0.3); border-radius: 12px; padding: 18px 22px; height: 100%;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
                        <span style="font-size: 1.15rem; font-weight: 700; color: #F8FAFC;">💻 GitHub Proof-of-Work</span>
                        <span style="background: rgba(52, 211, 153, 0.15); color: {status_color}; font-weight: 700; font-size: 0.95rem; padding: 4px 12px; border-radius: 20px; border: 1px solid {status_color};">
                            @{gh_report.username} ({gh_report.public_repos_count} Repos)
                        </span>
                    </div>
                    <p style="color: #94A3B8; font-size: 0.92rem; margin-bottom: 12px;">{gh_report.proof_of_work_summary}</p>
                    <div style="margin-bottom: 8px;">
                        <span style="color: #64748B; font-size: 0.82rem;">Verified Repo Languages:</span><br>
                        {languages_html}
                    </div>
                </div>
                """, unsafe_allow_html=True)
                if gh_report.top_repositories:
                    with st.expander("📦 View Verified Public Repositories"):
                        for repo in gh_report.top_repositories[:5]:
                            lang_badge = f" `[{repo.language}]`" if repo.language else ""
                            st.markdown(f"• [{repo.name}]({repo.url}){lang_badge} — {repo.description or 'No description'}")
            else:
                st.markdown("""
                <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(148, 163, 184, 0.2); border-radius: 12px; padding: 18px 22px; height: 100%;">
                    <span style="font-size: 1.15rem; font-weight: 700; color: #F8FAFC;">💻 GitHub Proof-of-Work</span>
                    <p style="color: #94A3B8; font-size: 0.92rem; margin-top: 10px;">
                        No public GitHub profile link detected in this resume. Adding a GitHub URL enables real-time repository verification against claimed technical competencies.
                    </p>
                </div>
                """, unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("### 🌟 Strategic Executive Advisory")
        english_summary = getattr(report, "executive_english_summary", "") or ""
        if english_summary:
            st.markdown(f'<div class="advisory-box"><strong>Executive Strategic Assessment:</strong><br><br>{english_summary}</div>', unsafe_allow_html=True)
        else:
            st.markdown(f'<div class="advisory-box"><strong>Executive Coaching Assessment:</strong><br><br>{report.executive_arabic_summary}</div>', unsafe_allow_html=True)

        if getattr(report, "executive_arabic_summary", ""):
            with st.expander("🌍 View Executive Strategic Coaching Notes"):
                st.markdown(f"""
                <div style="text-align: left; font-family: 'Plus Jakarta Sans', sans-serif; font-size: 1.0rem; line-height: 1.8; background: #111827; padding: 18px; border-radius: 8px; border-left: 4px solid #10B981;">
                    {report.executive_arabic_summary}
                </div>
                """, unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)

        with st.expander("📊 View Interactive Side-by-Side Match Matrix", expanded=True):
            matrix_data = []
            for ev in report.job_evaluations:
                matrix_data.append({
                    "Rank": f"#{ev.job_rank}",
                    "Target Role": ev.job_title,
                    "Company": ev.company,
                    "Overall Match": f"{ev.agent_match_score}%",
                    "Skills Match": f"{ev.agent_skills_score}%",
                    "Matched Stack": ", ".join(ev.matched_skills[:4]) if ev.matched_skills else "Core Domain",
                    "Technical Gaps": ", ".join(ev.missing_skills[:3]) if ev.missing_skills else "Zero Gap",
                })
            st.dataframe(matrix_data, use_container_width=True)

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown(f"### 🏆 Top Matched Opportunities ({len(report.job_evaluations)} Target Roles)")
        st.caption("Each match percentage, skills overlap, and seniority alignment score below was independently calculated and verified by the AI Agent.")

        for idx, ev in enumerate(report.job_evaluations, 1):
            with st.container():
                if ev.agent_match_score >= 85:
                    badge_class, tier_label = "score-badge-high", "Prime Alignment"
                elif ev.agent_match_score >= 70:
                    badge_class, tier_label = "score-badge-mid", "Strong Fit"
                else:
                    badge_class, tier_label = "score-badge-low", "Growth Potential"

                st.markdown(f"""
                <div class="job-card">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; flex-wrap: wrap; gap: 10px;">
                        <div>
                            <h4 style="margin: 0; color: #F8FAFC; font-size: 1.25rem;">#{ev.job_rank} | {ev.job_title}</h4>
                            <p style="margin: 4px 0 0 0; color: #94A3B8; font-size: 0.95rem;">
                                🏢 <strong>{ev.company}</strong> &nbsp;•&nbsp; 📍 {ev.location}
                            </p>
                        </div>
                        <div style="display: flex; align-items: center; gap: 12px;">
                            <span style="font-size: 0.8rem; color: #94A3B8; text-transform: uppercase; letter-spacing: 0.05em;">{tier_label}</span>
                            <span class="{badge_class}">{ev.agent_match_score}% Match</span>
                        </div>
                    </div>
                """, unsafe_allow_html=True)

                c1, c2, c3 = st.columns([1, 1, 1])
                c1.metric("Skills Overlap", f"{ev.agent_skills_score}%")
                c2.metric("Execution Readiness", f"{ev.agent_seniority_score}%")
                c3.metric("Capability Gap", f"+{ev.agent_gap_points_to_100}%")

                st.markdown(f"""
                <div style="background: rgba(15, 23, 42, 0.8); border-left: 4px solid #38BDF8; padding: 12px 16px; border-radius: 6px; margin: 12px 0;">
                    <strong style="color: #38BDF8;">🎯 Can Candidate Do This Job?</strong><br>
                    <span style="color: #E2E8F0; font-size: 0.95rem;">{ev.scoring_rationale}</span>
                </div>
                """, unsafe_allow_html=True)

                st.markdown(f"""
                <div style="background: rgba(16, 185, 129, 0.1); border: 1px solid rgba(16, 185, 129, 0.3); padding: 12px 16px; border-radius: 8px; margin-bottom: 14px;">
                    <strong style="color: #34D399;">📋 What Candidate Needs To Do To Apply:</strong><br>
                    <span style="color: #F1F5F9; font-size: 0.92rem;">{ev.exact_action_to_100}</span>
                </div>
                """, unsafe_allow_html=True)

                col_m1, col_m2 = st.columns(2)
                with col_m1:
                    st.markdown("**✅ Demonstrated Technical Skills:**")
                    if ev.matched_skills:
                        st.markdown("".join([f'<span class="skill-tag skill-matched">✓ {s}</span>' for s in ev.matched_skills]), unsafe_allow_html=True)
                    else:
                        st.caption("Baseline domain overlap.")
                with col_m2:
                    st.markdown("**❌ Practical Execution Gaps to Bridge:**")
                    if ev.missing_skills:
                        st.markdown("".join([f'<span class="skill-tag skill-missing">✗ {s}</span>' for s in ev.missing_skills]), unsafe_allow_html=True)
                    else:
                        st.caption("No significant skill gaps identified.")

                st.markdown("<br>", unsafe_allow_html=True)

                with st.expander("🔬 Technical Interview Preparation & Architecture"):
                    st.markdown(f"**❓ Likely Technical Interview Question:** *\"{ev.likely_interview_question}\"*")
                    st.info(f"**🔑 Winning Model Answer Strategy:** {ev.model_interview_answer_tip}")

                if getattr(ev, "cover_letter", None) or getattr(ev, "linkedin_pitch", None):
                    with st.expander("✉️ Tailored Cover Letter & LinkedIn Recruiter Outreach Pitch"):
                        out_tab1, out_tab2 = st.tabs(["📝 Tailored Cover Letter", "💬 LinkedIn / InMail Pitch"])
                        safe_comp = re.sub(r'[^a-zA-Z0-9]', '_', ev.company or 'Company')
                        safe_jid = re.sub(r'[^a-zA-Z0-9]', '_', str(ev.job_id or f"job_{idx}"))
                        c_text = ev.cover_letter or ""
                        l_text = ev.linkedin_pitch or ""
                        with out_tab1:
                            st.text_area("Customized Application Cover Letter:", value=c_text, height=230, key=f"cl_txt_{safe_jid}_{idx}")
                            st.download_button("📥 Download Cover Letter (.txt)", data=c_text, file_name=f"Cover_Letter_{safe_comp}_{idx}.txt", mime="text/plain", key=f"cl_btn_{safe_jid}_{idx}")
                        with out_tab2:
                            st.text_area("Concise LinkedIn / Recruiter InMail Message:", value=l_text, height=140, key=f"li_txt_{safe_jid}_{idx}")
                            st.download_button("📥 Download LinkedIn Pitch (.txt)", data=l_text, file_name=f"LinkedIn_Pitch_{safe_comp}_{idx}.txt", mime="text/plain", key=f"li_btn_{safe_jid}_{idx}")

                st.link_button(f"🔗 Apply Directly on {ev.company}", ev.source_url, use_container_width=True)
                st.markdown("</div>", unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("### 📝 Zero-Shot ATS Resume Makeovers (Google XYZ Formula)")
        st.caption("Re-engineering generic resume bullet points into measurable, high-impact accomplishments: *'Accomplished [X], as measured by [Y], by doing [Z]'*.")

        for idx, m in enumerate(report.ats_resume_makeovers, 1):
            with st.container():
                st.markdown(f"""
                <div class="makeover-container">
                    <div style="font-weight: 700; color: #38BDF8; margin-bottom: 10px;">
                        Makeover #{idx} — Target Section: {m.section}
                    </div>
                """, unsafe_allow_html=True)

                m_col1, m_col2 = st.columns(2)
                with m_col1:
                    st.markdown(f'<div class="before-box"><strong>❌ Before (Generic / Low Impact):</strong><br>"{m.before_bullet}"</div>', unsafe_allow_html=True)
                with m_col2:
                    st.markdown(f'<div class="after-box"><strong>✅ After (ATS & Recruiter Optimized):</strong><br>"{m.after_bullet}"</div>', unsafe_allow_html=True)

                st.markdown(f'<div style="margin-top: 10px; font-size: 0.85rem; color: #94A3B8;">💡 <strong>Recruiter & ATS Impact Rationale:</strong> {m.rationale}</div></div>', unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("### 🗺️ 12-Week Production Engineering Roadmap")
        st.caption("Systematic curriculum to eliminate identified technical gaps, master required architecture, and construct proof-of-work.")

        r_cols = st.columns(len(report.production_roadmap))
        for idx, phase in enumerate(report.production_roadmap):
            with r_cols[idx]:
                st.markdown(f"""
                <div class="roadmap-card">
                    <div>
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                            <span style="font-weight: 800; color: #38BDF8; font-size: 1.1rem;">Phase {phase.phase_number}</span>
                            <span style="background: #1E293B; color: #94A3B8; font-size: 0.75rem; padding: 3px 8px; border-radius: 4px;">{phase.duration_weeks}</span>
                        </div>
                        <h4 style="margin: 0 0 10px 0; color: #F1F5F9; font-size: 1.05rem;">{phase.phase_title}</h4>
                        <div style="margin-bottom: 12px;">
                            <span style="font-size: 0.8rem; color: #94A3B8;">Core Technologies:</span><br>
                            {' '.join([f'<span class="skill-tag">{t}</span>' for t in phase.core_technologies])}
                        </div>
                        <div style="font-size: 0.88rem; color: #CBD5E1; margin-bottom: 16px;">
                            <strong>Milestones:</strong>
                            <ul style="padding-left: 18px; margin: 6px 0 0 0;">
                                {''.join([f'<li>{m}</li>' for m in phase.weekly_milestones])}
                            </ul>
                        </div>
                    </div>
                    <div style="background: rgba(16, 185, 129, 0.1); border: 1px solid rgba(16, 185, 129, 0.25); border-radius: 8px; padding: 12px;">
                        <strong style="color: #34D399; font-size: 0.85rem;">🚀 Capstone Project:</strong><br>
                        <span style="font-weight: 600; color: #F1F5F9; font-size: 0.9rem;">{phase.capstone_project_title}</span>
                        <p style="margin: 4px 0 0 0; font-size: 0.8rem; color: #94A3B8;">{phase.capstone_project_description}</p>
                    </div>
                </div>
                """, unsafe_allow_html=True)

        st.markdown("<br><br>", unsafe_allow_html=True)

        full_dossier = {
            "metadata": {
                "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "source_resume": cv_name,
                "ai_provider": meta.get("provider", "gemini"),
                "model_architecture": meta.get("model", selected_model),
            },
            "candidate_profile": profile.model_dump(),
            "career_agent_report": report.model_dump(),
        }
        json_str = json.dumps(full_dossier, indent=2, ensure_ascii=False)

        col_exp1, col_exp2, col_exp3, col_exp4 = st.columns(4)
        with col_exp1:
            st.download_button("📥 Dossier (PDF)", data=ExportManager.to_pdf(report, profile), file_name=f"{Path(cv_name).stem}_Executive_Dossier.pdf", mime="application/pdf", use_container_width=True)
        with col_exp2:
            st.download_button("📄 Word (.docx)", data=ExportManager.to_docx(report, profile), file_name=f"{Path(cv_name).stem}_Career_Dossier.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", use_container_width=True)
        with col_exp3:
            st.download_button("📝 Markdown (.md)", data=ExportManager.to_markdown(report, profile), file_name=f"{Path(cv_name).stem}_Career_Plan.md", mime="text/markdown", use_container_width=True)
        with col_exp4:
            st.download_button("💾 Raw Data (JSON)", data=json_str, file_name=f"{Path(cv_name).stem}_intelligence_dossier.json", mime="application/json", use_container_width=True)
    else:
        st.info("👈 Select a benchmark resume or upload your PDF / DOCX in the sidebar, configure your preferences, and click **'Execute Matching Pipeline'**.")
