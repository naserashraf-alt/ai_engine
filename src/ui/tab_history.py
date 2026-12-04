"""
=============================================================================
src/ui/tab_history.py - Tab 3: Candidate Dossiers & Strategic Audit Log
=============================================================================
"""

import re
import streamlit as st
from src.pdf_generator import generate_career_dossier_pdf


def render_history_tab(get_db_instance):
    """Renders Tab 3: Stored candidate reports, evaluations, and PDF/JSON audit view."""
    st.markdown("### 📋 Candidate Dossiers & Historical Audit Log")
    st.caption("Complete repository of historical evaluations, computed match scores, and strategic career advisories stored in SQLite.")

    db_inst = get_db_instance()
    try:
        db_reports = db_inst.get_all_reports()
    except Exception:
        db_reports = []

    if db_reports:
        report_options = {
            f"Dossier #{r['id']} | {r['candidate_name']} — {r['target_domain']} (Top Match: {r.get('top_match_score', 0)}%) [{r['created_at'][:16]}]": r['id']
            for r in db_reports
        }
        selected_label = st.selectbox("Select Historical Dossier to Inspect:", list(report_options.keys()))
        selected_rep_id = report_options[selected_label]
        rep_full = db_inst.get_report(selected_rep_id)

        if rep_full:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Candidate Name", rep_full.get("candidate_name") or "Candidate")
            c2.metric("Specialization", rep_full.get("target_domain") or "Tech")
            c3.metric("Evaluated Opportunities", len(rep_full.get("evaluations", [])))
            c4.metric("Source Document", rep_full.get("source_cv") or "PDF Resume")

            if rep_full.get("seniority_assessment"):
                st.markdown(f"**Seniority Assessment:** `{rep_full.get('seniority_assessment')}`")

            eng_sum = rep_full.get("report", {}).get("executive_english_summary")
            if eng_sum:
                st.markdown(f'<div class="advisory-box"><strong>Archived Strategic Summary:</strong><br><br>{eng_sum}</div>', unsafe_allow_html=True)
            elif rep_full.get("executive_arabic_summary"):
                with st.expander("🌍 View Arabic Coaching Notes"):
                    st.markdown(f"""
                    <div style="direction: rtl; text-align: right; font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 1.05rem; line-height: 1.8; background: #111827; padding: 18px; border-radius: 8px;">
                        {rep_full.get("executive_arabic_summary")}
                    </div>
                    """, unsafe_allow_html=True)

            evals = rep_full.get("evaluations", [])
            if evals:
                st.markdown(f"#### 🏆 Evaluated Opportunities ({len(evals)} Roles)")
                for ev in evals:
                    with st.expander(f"#{ev.get('job_rank')} | {ev.get('job_title')} @ {ev.get('company')} — {ev.get('agent_match_score')}% Match ({ev.get('location')})"):
                        ec1, ec2, ec3 = st.columns(3)
                        ec1.metric("Skills Overlap", f"{ev.get('agent_skills_score')}%")
                        ec2.metric("Seniority Alignment", f"{ev.get('agent_seniority_score')}%")
                        ec3.metric("Gap to 100%", f"+{ev.get('agent_gap_points_to_100')}%")
                        st.markdown(f"💡 **Capability Assessment:** {ev.get('scoring_rationale')}")
                        if ev.get("exact_action_to_100"):
                            st.info(f"📋 **What Candidate Needs To Do To Apply:** {ev.get('exact_action_to_100')}")
                        if ev.get("source_url"):
                            st.link_button(f"🔗 Apply on {ev.get('company')}", ev.get("source_url"))

            col_hist_pdf, col_hist_json = st.columns([1, 1])
            with col_hist_pdf:
                try:
                    hist_rep = rep_full.get("report")
                    if hist_rep:
                        hist_pdf = generate_career_dossier_pdf(hist_rep)
                        safe_cand = re.sub(r'[^a-zA-Z0-9]', '_', rep_full.get('candidate_name') or 'Candidate')
                        st.download_button(
                            label=f"📥 Download Dossier #{selected_rep_id} (PDF)",
                            data=hist_pdf,
                            file_name=f"Dossier_{selected_rep_id}_{safe_cand}.pdf",
                            mime="application/pdf",
                            key=f"hist_pdf_btn_{selected_rep_id}",
                            use_container_width=True,
                        )
                except Exception as e:
                    st.caption(f"PDF generation error: {e}")

            with col_hist_json:
                with st.expander("📄 View Full Raw Intelligence Dossier (JSON)"):
                    st.json(rep_full.get("report"))
    else:
        st.info("No historical dossiers recorded in the SQLite database yet. Run an analysis in Tab 1 to populate the audit log.")
