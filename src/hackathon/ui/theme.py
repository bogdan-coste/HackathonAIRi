"""ROSPIN dark-space visual theme, responsive CSS, SVG emblem, and hero banner."""

from __future__ import annotations

import streamlit as st

ROSPIN_BRAND_SVG = (
    '<svg width="34" height="34" viewBox="0 0 40 40" fill="none" '
    'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<circle cx="20" cy="20" r="18" stroke="rgba(248,250,252,0.22)" stroke-width="1.2"/>'
    '<ellipse cx="20" cy="20" rx="16" ry="7" transform="rotate(-28 20 20)" stroke="#C8675E" stroke-width="2"/>'
    '<circle cx="20" cy="20" r="4.5" fill="#F8FAFC"/>'
    '<circle cx="31.5" cy="13.5" r="2.6" fill="#38BDF8"/>'
    "</svg>"
)

RESPONSIVE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap');

.stApp {
    background:
        radial-gradient(900px 480px at 85% -5%, rgba(56, 189, 248, 0.13), transparent 60%),
        radial-gradient(760px 420px at 10% 0%, rgba(200, 103, 94, 0.14), transparent 58%),
        linear-gradient(180deg, #060914 0%, #090F1E 55%, #060914 100%) !important;
    color: #F8FAFC !important;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
}

header[data-testid="stHeader"] {
    background: rgba(6, 9, 20, 0.72) !important;
    backdrop-filter: blur(10px);
    border-bottom: 1px solid rgba(148, 163, 184, 0.12);
}

/* Hide Streamlit Deploy button, developer menu, and footer */
.stAppDeployButton,
div[data-testid="stToolbarActions"],
div[data-testid="stMainMenu"],
#MainMenu,
footer {
    display: none !important;
    visibility: hidden !important;
}

section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0B1222 0%, #070B16 100%) !important;
    border-right: 1px solid rgba(148, 163, 184, 0.14) !important;
}

.block-container {
    max-width: 1120px;
    padding-top: 2.25rem;
    padding-bottom: 3rem;
}

h1, h2, h3, h4 {
    font-family: 'Space Grotesk', 'Inter', sans-serif !important;
    letter-spacing: -0.02em;
    color: #F8FAFC !important;
}

.rospin-hero {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 1.25rem 1.5rem;
    margin-bottom: 1.25rem;
    border-radius: 14px;
    background:
        radial-gradient(480px 180px at 95% 15%, rgba(200, 103, 94, 0.22), transparent 65%),
        linear-gradient(135deg, rgba(15, 23, 42, 0.92), rgba(11, 18, 34, 0.88));
    border: 1px solid rgba(148, 163, 184, 0.18);
    box-shadow: 0 12px 32px rgba(2, 6, 23, 0.45);
}
.rospin-hero-left { display: flex; align-items: center; gap: 0.9rem; }
.rospin-wordmark {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 1.35rem;
    font-weight: 700;
    letter-spacing: 0.14em;
    color: #FFFFFF;
    line-height: 1.1;
}
.rospin-tagline {
    font-size: 0.78rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #94A3B8;
    margin-top: 0.15rem;
}
.rospin-pillars { display: flex; flex-wrap: wrap; gap: 0.4rem; }
.rospin-pill {
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    padding: 0.25rem 0.65rem;
    border-radius: 999px;
    background: rgba(248, 250, 252, 0.06);
    border: 1px solid rgba(148, 163, 184, 0.22);
    color: #CBD5E1;
}
.rospin-pill-accent {
    background: rgba(200, 103, 94, 0.18);
    border-color: rgba(200, 103, 94, 0.48);
    color: #F8C4BD;
}

.rospin-sidebar-brand {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding-bottom: 0.75rem;
    margin-bottom: 0.75rem;
    border-bottom: 1px solid rgba(148, 163, 184, 0.14);
}

div[data-testid="stVerticalBlockBorderWrapper"] {
    background: rgba(15, 23, 42, 0.62) !important;
    border: 1px solid rgba(148, 163, 184, 0.18) !important;
    border-radius: 12px !important;
    backdrop-filter: blur(8px);
    transition: border-color 0.18s ease, box-shadow 0.18s ease;
}
div[data-testid="stVerticalBlockBorderWrapper"]:hover {
    border-color: rgba(200, 103, 94, 0.42) !important;
}

details[data-testid="stExpander"] {
    background: rgba(15, 23, 42, 0.52) !important;
    border: 1px solid rgba(148, 163, 184, 0.18) !important;
    border-radius: 12px !important;
}

button[kind="primary"] {
    background: linear-gradient(135deg, #C8675E 0%, #B2524A 100%) !important;
    border: 1px solid rgba(255, 255, 255, 0.14) !important;
    color: #FFFFFF !important;
    font-weight: 600 !important;
    border-radius: 9px !important;
    box-shadow: 0 4px 14px rgba(200, 103, 94, 0.28);
}
button[kind="primary"]:hover {
    background: linear-gradient(135deg, #D9776E 0%, #C8675E 100%) !important;
}
button[kind="secondary"],
div[data-testid="stDownloadButton"] button {
    background: rgba(30, 41, 59, 0.75) !important;
    border: 1px solid rgba(148, 163, 184, 0.25) !important;
    color: #F1F5F9 !important;
    border-radius: 9px !important;
}
button[kind="secondary"]:hover,
div[data-testid="stDownloadButton"] button:hover {
    border-color: #C8675E !important;
    color: #FFFFFF !important;
}

div[data-testid="stSegmentedControl"] [role="radiogroup"],
div[data-testid="stButtonGroup"] {
    flex-wrap: wrap !important;
    gap: 0.4rem !important;
}
div[data-testid="stSegmentedControl"] button[aria-checked="true"],
div[data-testid="stButtonGroup"] button[aria-pressed="true"] {
    background: rgba(200, 103, 94, 0.22) !important;
    border-color: #C8675E !important;
    color: #FFFFFF !important;
}

div[data-testid="stMetric"] {
    background: rgba(15, 23, 42, 0.65);
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 12px;
    padding: 0.85rem 1rem;
}

div[data-testid="stMarkdownContainer"] p,
div[data-testid="stMarkdownContainer"] code {
    overflow-wrap: anywhere;
    word-break: break-word;
}

button:focus-visible,
input:focus-visible,
select:focus-visible,
textarea:focus-visible {
    outline: 2px solid #38BDF8 !important;
    outline-offset: 2px !important;
}

mark {
    background-color: rgba(250, 204, 21, 0.92);
    color: #060914;
    padding: 0.05rem 0.25rem;
    border-radius: 4px;
    font-weight: 700;
}

@media (max-width: 640px) {
    .block-container {
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
        padding-top: 2.75rem !important;
    }
    .rospin-hero {
        flex-direction: column;
        align-items: flex-start;
        padding: 1rem;
    }
    h1 { font-size: 1.45rem !important; line-height: 1.25 !important; }
    h2, h3 { font-size: 1.15rem !important; }
    div[data-testid="stHorizontalBlock"] {
        flex-direction: column !important;
        gap: 0.5rem !important;
    }
    div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
        width: 100% !important;
        flex: 1 1 100% !important;
        min-width: 100% !important;
    }
    button[kind="primary"],
    button[kind="secondary"],
    div[data-testid="stDownloadButton"] button {
        min-height: 2.6rem !important;
        width: 100% !important;
    }
}
</style>
"""


def inject_theme() -> None:
    st.markdown(RESPONSIVE_CSS, unsafe_allow_html=True)


def render_hero_banner(subtitle: str, badge: str = "ROSPIN Platform") -> None:
    st.html(
        f"""
        <div class="rospin-hero">
            <div class="rospin-hero-left">
                {ROSPIN_BRAND_SVG}
                <div>
                    <div class="rospin-wordmark">ROSPIN</div>
                    <div class="rospin-tagline">{subtitle}</div>
                </div>
            </div>
            <div class="rospin-pillars">
                <span class="rospin-pill rospin-pill-accent">{badge}</span>
                <span class="rospin-pill">Technology</span>
                <span class="rospin-pill">Education</span>
                <span class="rospin-pill">Community</span>
            </div>
        </div>
        """
    )
