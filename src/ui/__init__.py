"""
=============================================================================
src/ui - Modular Streamlit Dashboard Components for Masarak (مسارك)
=============================================================================
"""

from src.ui.styles import DARK_THEME_CSS, HERO_HEADER_HTML
from src.ui.tab_matching import render_matching_tab
from src.ui.tab_explorer import render_explorer_tab
from src.ui.tab_history import render_history_tab

__all__ = [
    "DARK_THEME_CSS",
    "HERO_HEADER_HTML",
    "render_matching_tab",
    "render_explorer_tab",
    "render_history_tab",
]
