"""
=============================================================================
app.py - Masarak (مسارك): Autonomous Career Matching & Market Intelligence UI
=============================================================================
"""

import os
import sys
import streamlit as st

st.set_page_config(
    page_title="مسارك (Masarak) | AI Career Matching & Intelligence",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="expanded",
)

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import config
from src.matcher import JobMatcher
from src.database import JobsDatabase
from src.ui import (
    DARK_THEME_CSS,
    HERO_HEADER_HTML,
    render_matching_tab,
    render_explorer_tab,
    render_history_tab,
)

st.markdown(DARK_THEME_CSS, unsafe_allow_html=True)


@st.cache_resource
def get_matcher() -> JobMatcher:
    return JobMatcher()


@st.cache_resource
def get_db_instance() -> JobsDatabase:
    inst = JobsDatabase()
    inst.bootstrap_if_empty()
    return inst


@st.cache_data
def load_sample_cv_list():
    sample_dir = config.SAMPLE_CVS_DIR
    if os.path.exists(sample_dir):
        return [f for f in sorted(os.listdir(sample_dir)) if f.lower().endswith((".pdf", ".docx", ".doc"))]
    return []


def get_country_options():
    return [
        ("🌐 Global / Worldwide (All Roles)", None, False),
        ("💻 Remote-Only Opportunities", None, True),
        ("🇪🇬 Egypt", "Egypt", False),
        ("🇸🇦 Saudi Arabia", "Saudi Arabia", False),
        ("🇦🇪 United Arab Emirates", "UAE", False),
        ("🌴 Gulf Cooperation Council (GCC)", "Gulf", False),
        ("🇩🇪 Germany", "Germany", False),
        ("🇬🇧 United Kingdom", "United Kingdom", False),
        ("🇺🇸 United States", "USA", False),
        ("🇫🇷 France", "France", False),
        ("🇳🇱 Netherlands", "Netherlands", False),
        ("🇨🇭 Switzerland", "Switzerland", False),
    ]


with st.sidebar:
    st.markdown("""
    <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 8px;">
        <span style="font-size: 2rem;">🚀</span>
        <div>
            <h3 style="margin: 0; font-size: 1.25rem; font-weight: 700; color: #F8FAFC;">مسارك</h3>
            <span style="font-size: 0.75rem; color: #94A3B8; text-transform: uppercase; letter-spacing: 0.05em;">Masarak AI Engine</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class="status-pill" style="margin-bottom: 16px;">
        <span style="height: 7px; width: 7px; background-color: #10B981; border-radius: 50%; display: inline-block;"></span>
        SQLite FTS5 Engine Active
    </div>
    """, unsafe_allow_html=True)

    st.markdown("#### 1. Candidate Resume Intake")
    cv_source = st.radio(
        "Select Resume Source:",
        ["Preloaded Benchmark Profiles", "Upload Custom PDF Resume"],
        index=0,
        label_visibility="collapsed",
    )

    target_pdf_path = None
    if cv_source == "Preloaded Benchmark Profiles":
        sample_cvs = load_sample_cv_list()
        if sample_cvs:
            selected_cv_name = st.selectbox(
                "Select Candidate Profile:",
                sample_cvs,
                index=0,
                format_func=lambda name: f"📄 {name.replace('_', ' ').replace('.pdf', '').replace('.docx', '')}",
            )
            target_pdf_path = os.path.join(config.SAMPLE_CVS_DIR, selected_cv_name)
        else:
            st.warning("No sample resumes located in data/sample_cvs directory.")
    else:
        uploaded_file = st.file_uploader("Upload Resume (PDF or DOCX):", type=["pdf", "docx"])
        if uploaded_file:
            os.makedirs(config.SAMPLE_CVS_DIR, exist_ok=True)
            saved_path = os.path.join(config.SAMPLE_CVS_DIR, uploaded_file.name)
            with open(saved_path, "wb") as f:
                f.write(uploaded_file.getbuffer())
            target_pdf_path = saved_path
            st.success(f"✓ Uploaded: {uploaded_file.name}")

    st.markdown("---")
    st.markdown("#### 2. Market & Placement Filter")
    country_choices = get_country_options()
    selected_country_idx = st.selectbox(
        "Geographic Target Market:",
        range(len(country_choices)),
        format_func=lambda idx: country_choices[idx][0],
        index=0,
    )
    _, chosen_country, chosen_remote = country_choices[selected_country_idx]
    top_n_jobs = st.slider("Top Matched Roles to Evaluate:", min_value=2, max_value=8, value=4, step=1)

    st.markdown("---")
    st.markdown("#### 3. Frontier AI Orchestrator")
    ai_provider = st.selectbox(
        "Engine Provider:",
        ["gemini", "openai", "ollama"],
        format_func=lambda p: {"gemini": "Google Gemini (Recommended)", "openai": "OpenAI Flagship", "ollama": "Local Host (Ollama)"}.get(p, p),
    )

    if ai_provider == "gemini":
        gemini_model_options = [
            ("gemini-3.8-flash", "⚡ Gemini 3.8 Flash (Recommended Low-Latency Default)"),
            ("gemini-4-hydrogen", "🚀 Gemini 4 Hydrogen (Fast Agentic Workflows)"),
            ("gemini-4-argon", "🧠 Gemini 4 Argon (Efficient Frontier Reasoning)"),
            ("gemini-4-neon", "✨ Gemini 4 Neon (Fast Frontier Multimodal)"),
            ("gemini-4-carbon", "👑 Gemini 4 Carbon (Strongest Flagship Reasoning)"),
        ]
        selected_model_idx = st.selectbox("Model Architecture:", range(len(gemini_model_options)), format_func=lambda i: gemini_model_options[i][1], index=0)
        selected_model = gemini_model_options[selected_model_idx][0]
        api_key_configured = bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
        status_text = "🟢 API Key Verified" if api_key_configured else "🟡 Smart Heuristic Fallback"
        st.caption(f"Status: **{status_text}** | Architecture: `{selected_model}`")
    elif ai_provider == "openai":
        openai_options = [
            ("gpt-4o", "🎯 GPT-4o (Flagship Multimodal)"),
            ("o3-mini", "🧠 o3-mini (Frontier STEM Reasoning)"),
            ("o1", "👑 o1 (Deep Step-by-Step Reasoning)"),
        ]
        selected_model_idx = st.selectbox("Model Architecture:", range(len(openai_options)), format_func=lambda i: openai_options[i][1], index=0)
        selected_model = openai_options[selected_model_idx][0]
        api_key_configured = bool(os.getenv("OPENAI_API_KEY"))
        st.caption(f"Status: **{'🟢 API Key Verified' if api_key_configured else '🟡 Smart Heuristic Fallback'}**")
    else:
        selected_model = "llama3.3"
        st.caption("Local Host Target: `http://localhost:11434`")

    st.markdown("<br>", unsafe_allow_html=True)
    run_btn = st.button("⚡ Execute Matching Pipeline", use_container_width=True, type="primary")

    st.markdown("---")
    try:
        _live_active_cnt = get_db_instance().get_total_count()
    except Exception:
        _live_active_cnt = 0
    st.markdown(f"""
    <div style="font-size: 0.75rem; color: #64748B; line-height: 1.5;">
        <strong>Indexed Jobs:</strong> {_live_active_cnt:,} Active<br>
        <strong>Retrieval:</strong> Neural + FTS5 Hybrid<br>
        <strong>Architecture:</strong> Masarak Engine V3
    </div>
    """, unsafe_allow_html=True)


st.markdown(HERO_HEADER_HTML, unsafe_allow_html=True)

tab_agent, tab_explorer, tab_history = st.tabs([
    "🎯 AI Career Matching & Advisory",
    "🌐 Market Intelligence & Jobs Explorer",
    "📋 Strategic Dossiers & Audit Log",
])

with tab_agent:
    render_matching_tab(
        run_btn=run_btn,
        target_pdf_path=target_pdf_path,
        chosen_country=chosen_country,
        chosen_remote=chosen_remote,
        top_n_jobs=top_n_jobs,
        ai_provider=ai_provider,
        selected_model=selected_model,
        get_matcher=get_matcher,
        get_db_instance=get_db_instance,
    )

with tab_explorer:
    render_explorer_tab(
        country_choices=country_choices,
        get_db_instance=get_db_instance,
        get_matcher=get_matcher,
    )

with tab_history:
    render_history_tab(get_db_instance=get_db_instance)
