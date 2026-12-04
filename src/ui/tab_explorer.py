"""
=============================================================================
src/ui/tab_explorer.py - Tab 2: Global Tech Jobs Market Explorer (FTS5)
=============================================================================
"""

import time
import streamlit as st


def render_explorer_tab(country_choices, get_db_instance, get_matcher):
    """Renders Tab 2: Active Tech Jobs Market Explorer with FTS5 + symbol-safe filtering."""
    st.markdown("### 📊 Active Tech Jobs Market Explorer")
    st.caption("Powered by high-performance SQLite FTS5 & neural embeddings across verified active opportunities worldwide.")

    db_inst = get_db_instance()
    try:
        db_stats = db_inst.get_stats()
        m_c1, m_c2, m_c3, m_c4 = st.columns(4)
        m_c1.metric("Total Active Jobs", f"{db_stats['total_jobs']:,}")
        m_c2.metric("Remote Opportunities", f"{db_stats['total_remote']:,}")
        m_c3.metric("Indexed Employers", f"{db_stats['unique_companies']:,}")
        m_c4.metric("Database Storage", f"{db_stats['db_size_mb']} MB")
    except Exception as e:
        st.warning(f"Database statistics notice: {e}")

    st.markdown("---")

    exp_col1, exp_col2 = st.columns([1, 2])
    with exp_col1:
        exp_country_idx = st.selectbox(
            "Geographic Partition:",
            range(len(country_choices)),
            format_func=lambda idx: country_choices[idx][0],
            key="explorer_partition",
        )
        _, e_country, e_remote = country_choices[exp_country_idx]

    with exp_col2:
        search_query = st.text_input(
            "⚡ Instant Full-Text Search (Title, Company, or Tech Stack):",
            placeholder="e.g. Python, .NET, C++, Machine Learning, React, DevOps, FastAPI...",
        )

    matcher_inst = get_matcher()

    q_start = time.time()
    if search_query and len(search_query.strip()) >= 2:
        try:
            filtered_jobs = db_inst.search_jobs(
                search_query.strip(),
                limit=50,
                country=e_country,
                remote_only=e_remote,
            )
            q_time = round(time.time() - q_start, 4)
            st.markdown(f"🔍 Found **{len(filtered_jobs)}** results matching `'{search_query}'` via Indexed Search (**{q_time}s**):")
        except Exception:
            raw_jobs = matcher_inst.load_jobs(country=e_country, remote_only=e_remote)
            sq = search_query.lower()
            filtered_jobs = [
                j for j in raw_jobs
                if sq in (j.get("title") or "").lower()
                or sq in (j.get("company") or "").lower()
                or sq in (j.get("cleaned_description") or "").lower()
            ]
            q_time = round(time.time() - q_start, 4)
            st.markdown(f"Found **{len(filtered_jobs)}** results matching `'{search_query}'` (**{q_time}s**):")
    else:
        filtered_jobs = matcher_inst.load_jobs(country=e_country, remote_only=e_remote)
        label = "Remote Only" if e_remote else (e_country or "All Worldwide")
        st.markdown(f"Displaying **{min(len(filtered_jobs), 30)}** of **{len(filtered_jobs)}** active opportunities ({label}):")

    for j in filtered_jobs[:30]:
        with st.expander(f"💼 {j.get('title')} — {j.get('company')} ({j.get('location')})"):
            c1, c2 = st.columns([3, 1])
            with c1:
                st.markdown(f"""
                **Seniority:** `{j.get('experience_level', 'Mid-Level')}` &nbsp;|&nbsp;
                **Work Mode:** `{j.get('work_mode', 'On-site')}` &nbsp;|&nbsp;
                **Source Platform:** `{j.get('source_api', 'Aggregated')}`
                """)
                req_s = j.get("required_skills") or []
                if req_s:
                    st.markdown("**Skills / Technologies:** " + " ".join([f"`{s}`" for s in req_s[:10]]))
                desc = j.get("cleaned_description") or j.get("description") or "No detailed description available."
                st.caption(desc[:450] + "...")
            with c2:
                url = j.get("source_url") or j.get("apply_url") or "#"
                st.link_button("🔗 Apply Directly", url, use_container_width=True)
