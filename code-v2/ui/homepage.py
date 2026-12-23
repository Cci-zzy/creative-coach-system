"""Landing page for the creativity coach."""
from pathlib import Path

import streamlit as st

from ui.styles import BRAND_CSS


_ASSETS = Path(__file__).with_name("home")
_CHROME = """
<style>
[data-testid="stAppViewContainer"] { background: #060a14; }
[data-testid="stHeader"], [data-testid="stSidebarCollapsedControl"] {
    display: none;
}
[data-testid="stMainBlockContainer"] {
    max-width: none;
    padding: 0;
}
</style>
"""


def render_homepage() -> bool:
    st.html(_CHROME)
    landing = st.components.v2.component(
        "creativity_coach_home",
        html=(_ASSETS / "index.html").read_text(encoding="utf-8"),
        css=BRAND_CSS + (_ASSETS / "home.css").read_text(encoding="utf-8"),
        js=(_ASSETS / "light.js").read_text(encoding="utf-8"),
    )
    result = landing(key="creativity_coach_landing", on_enter_change=lambda: None)
    return result.get("enter") is True
