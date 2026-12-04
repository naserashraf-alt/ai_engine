"""
=============================================================================
src/ui/styles.py - Masarak Executive Dark Glassmorphic CSS & Header Markup
=============================================================================
"""

DARK_THEME_CSS = """
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    }

    .hero-container {
        padding: 1.5rem 0 1.2rem 0;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08);
        margin-bottom: 1.5rem;
    }
    .hero-title {
        font-size: 2.3rem;
        font-weight: 800;
        letter-spacing: -0.025em;
        background: linear-gradient(135deg, #38BDF8 0%, #818CF8 50%, #C084FC 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.35rem;
    }
    .hero-subtitle {
        font-size: 1.02rem;
        color: #94A3B8;
        font-weight: 400;
        line-height: 1.5;
    }

    .status-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: rgba(16, 185, 129, 0.12);
        color: #34D399;
        border: 1px solid rgba(16, 185, 129, 0.25);
        border-radius: 9999px;
        padding: 4px 12px;
        font-size: 0.8rem;
        font-weight: 600;
    }

    .executive-card {
        background: rgba(15, 23, 42, 0.7);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 12px;
        padding: 20px;
        backdrop-filter: blur(12px);
        margin-bottom: 16px;
        box-shadow: 0 4px 20px -2px rgba(0, 0, 0, 0.4);
    }

    .job-card {
        background: #0B1120;
        border: 1px solid #1E293B;
        border-radius: 12px;
        padding: 22px;
        margin-bottom: 18px;
        transition: all 0.2s ease-in-out;
        position: relative;
    }
    .job-card:hover {
        border-color: #38BDF8;
        box-shadow: 0 8px 30px rgba(56, 189, 248, 0.12);
        transform: translateY(-2px);
    }

    .score-badge-high {
        background: linear-gradient(135deg, #059669 0%, #10B981 100%);
        color: #FFFFFF;
        padding: 6px 14px;
        border-radius: 8px;
        font-weight: 800;
        font-size: 1.15rem;
        letter-spacing: -0.02em;
        box-shadow: 0 2px 10px rgba(16, 185, 129, 0.3);
    }
    .score-badge-mid {
        background: linear-gradient(135deg, #0284C7 0%, #06B6D4 100%);
        color: #FFFFFF;
        padding: 6px 14px;
        border-radius: 8px;
        font-weight: 800;
        font-size: 1.15rem;
        letter-spacing: -0.02em;
        box-shadow: 0 2px 10px rgba(6, 182, 212, 0.3);
    }
    .score-badge-low {
        background: linear-gradient(135deg, #4F46E5 0%, #6366F1 100%);
        color: #FFFFFF;
        padding: 6px 14px;
        border-radius: 8px;
        font-weight: 800;
        font-size: 1.15rem;
    }

    .skill-tag {
        display: inline-flex;
        align-items: center;
        background: #1E293B;
        color: #E2E8F0;
        padding: 4px 10px;
        border-radius: 6px;
        font-size: 0.8rem;
        font-weight: 500;
        margin: 3px 4px 3px 0;
        border: 1px solid #334155;
    }
    .skill-matched {
        background: rgba(6, 78, 59, 0.55);
        color: #34D399;
        border: 1px solid rgba(16, 185, 129, 0.4);
        font-weight: 600;
    }
    .skill-missing {
        background: rgba(69, 10, 10, 0.55);
        color: #F87171;
        border: 1px solid rgba(239, 68, 68, 0.4);
        font-weight: 600;
    }

    .advisory-box {
        background: linear-gradient(145deg, #0F172A 0%, #1E1B4B 100%);
        border: 1px solid #4338CA;
        border-left: 5px solid #6366F1;
        border-radius: 12px;
        padding: 22px;
        color: #F1F5F9;
        font-size: 1.02rem;
        line-height: 1.7;
        margin-bottom: 24px;
        box-shadow: 0 10px 25px -5px rgba(99, 102, 241, 0.15);
    }

    .makeover-container {
        background: #0B1120;
        border: 1px solid #1E293B;
        border-radius: 10px;
        padding: 16px;
        margin-bottom: 14px;
    }
    .before-box {
        background: rgba(69, 10, 10, 0.3);
        border: 1px solid rgba(239, 68, 68, 0.3);
        border-radius: 8px;
        padding: 12px;
        color: #FCA5A5;
        font-size: 0.92rem;
    }
    .after-box {
        background: rgba(6, 78, 59, 0.3);
        border: 1px solid rgba(16, 185, 129, 0.3);
        border-radius: 8px;
        padding: 12px;
        color: #6EE7B7;
        font-size: 0.92rem;
        font-weight: 500;
    }

    .roadmap-card {
        background: #0B1120;
        border: 1px solid #1E293B;
        border-radius: 12px;
        padding: 20px;
        height: 100%;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }

    section[data-testid="stSidebar"] {
        background-color: #0B101B;
        border-right: 1px solid #1E293B;
    }
</style>
"""

HERO_HEADER_HTML = """
<div class="hero-container">
    <div class="hero-title">منصة مسارك (Masarak) — Autonomous Career Matching & Market Intelligence</div>
    <div class="hero-subtitle">
        منصة مسارك: Frontier AI Resume Extraction • Seniority-Aware Job Matching • Strategic Executive Advisory & ATS Optimization
    </div>
</div>
"""
