
import base64
import os
import json
import html
import mimetypes
import re
from pathlib import Path
from datetime import datetime
from urllib.parse import quote
import requests
import streamlit as st
import streamlit.components.v1 as components
from backend.core.config import settings
from backend.services.document_service import SUPPORTED_EXTENSIONS as BACKEND_SUPPORTED_EXTENSIONS
from backend.services import user_workspace_service
from backend.ui import auth_pages

# =========================================================
# REE - ENTERPRISE KNOWLEDGE INTELLIGENCE
# Enterprise Intelligence Platform
# =========================================================

API_BASE_URL = settings.API_BASE_URL
BRAND_MARK_PATH = Path(__file__).resolve().parent / "assets" / "ree_favicon.png"
BRAND_MARK_DATA_URI = "data:image/png;base64," + base64.b64encode(BRAND_MARK_PATH.read_bytes()).decode("ascii")

DOCUMENT_FOLDER = settings.DOCUMENT_FOLDER
METADATA_FILE = settings.METADATA_PATH

SUPPORTED_EXTENSIONS = sorted(ext.lstrip(".") for ext in BACKEND_SUPPORTED_EXTENSIONS)

SUPPORTED_SUFFIXES = {f".{ext}" for ext in SUPPORTED_EXTENSIONS}

# =========================================================
# PAGE CONFIGURATION
# =========================================================

st.set_page_config(
    page_title="REE",
    page_icon=str(Path(__file__).resolve().parent / "assets" / "ree_favicon.png"),
    layout="wide",
    initial_sidebar_state="expanded"
)

# =========================================================
# SESSION STATE
# =========================================================

DEFAULTS = {
    "account_page": None,
    "main_page": "Dashboard",
    "profile_name": "User",
    "profile_email": "",
    "profile_department": "",
    "profile_job_title": "User",
    "dark_mode": False,
    "chat_history": [],
    "pending_question": None,
    "notification_message": None,
}

for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value

PROFILE_PAGE_NAMES = {
    "My Profile",
    "Account Settings",
    "Security",
    "Appearance",
    "Activity History",
    "Help & Support",
    "Sign Out",
}

pending_profile_page = st.query_params.get("profile_section")
if pending_profile_page in PROFILE_PAGE_NAMES:
    del st.query_params["profile_section"]

NAV_ITEMS = [
    ("Dashboard", ":material/dashboard:"),
    ("Knowledge Assistant", ":material/forum:"),
    ("Document Library", ":material/folder:"),
    ("Upload Documents", ":material/upload_file:"),
    ("Analytics", ":material/analytics:"),
    ("Settings", ":material/settings:"),
]
active_nav_slug = st.session_state.main_page.lower().replace(" ", "_")


def auth_cookies():
    try:
        return st.context.cookies
    except Exception:
        return {}


def api_request(method, path, **kwargs):
    """Send authenticated API requests with this browser's session and CSRF token."""
    cookies = auth_cookies()
    token = cookies.get(settings.AUTH_SESSION_COOKIE)
    csrf = cookies.get(settings.AUTH_CSRF_COOKIE)
    request_cookies = {settings.AUTH_SESSION_COOKIE: token} if token else {}
    headers = dict(kwargs.pop("headers", {}) or {})
    if method.upper() not in {"GET", "HEAD", "OPTIONS"} and csrf:
        headers["X-CSRF-Token"] = csrf
    return requests.request(
        method,
        f"{API_BASE_URL}{path}",
        cookies=request_cookies,
        headers=headers,
        **kwargs,
    )


def profile_initials(value):
    parts = [part for part in str(value or "").strip().split() if part]
    if not parts:
        return "U"
    return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper()


def render_auth_flow():
    query_page = st.query_params.get("auth_page", "landing")
    if query_page not in {"landing", "login", "signup", "forgot", "reset", "terms", "privacy", "unavailable"}:
        query_page = "landing"
    theme_param = st.query_params.get("auth_theme")
    if theme_param in {"light", "dark"}:
        st.session_state.dark_mode = theme_param == "dark"

    token = auth_cookies().get(settings.AUTH_SESSION_COOKIE)
    current_user = None
    backend_error = ""
    if token:
        try:
            response = requests.get(
                f"{API_BASE_URL}/auth/me",
                cookies={settings.AUTH_SESSION_COOKIE: token},
                timeout=4,
            )
            if response.ok:
                current_user = response.json().get("user")
            elif response.status_code == 401:
                st.query_params["auth_page"] = "login"
                if not st.query_params.get("auth_notice"):
                    st.query_params["auth_error"] = "session_invalid"
                query_page = "login"
            else:
                backend_error = "backend_unavailable"
        except (requests.exceptions.RequestException, ValueError):
            backend_error = "backend_unavailable"
    elif query_page in {"login", "signup", "forgot", "reset"}:
        try:
            health_response = requests.get(f"{API_BASE_URL}/", timeout=1.5)
            health_response.raise_for_status()
        except requests.exceptions.RequestException:
            backend_error = "backend_unavailable"

    if current_user:
        user_id = current_user.get("id")
        if st.session_state.get("_auth_user_id") != user_id:
            st.session_state.chat_history = []
            st.session_state.pending_question = None
            st.session_state.account_page = None
            st.session_state.profile_backend_loaded = False
        st.session_state._auth_user_id = user_id
        st.session_state.profile_user_id = user_id
        st.session_state.auth_user = current_user
        st.session_state.profile_name = current_user.get("name", "User")
        st.session_state.profile_email = current_user.get("email", "")
        st.session_state.profile_department = current_user.get("department", "")
        st.session_state.profile_job_title = current_user.get("job_title", "User")
        flash = st.query_params.get("auth_notice")
        if flash == "welcome":
            st.session_state.auth_flash = "Signed in successfully."
        for key in ("auth_page", "auth_notice", "auth_error", "auth_theme", "token"):
            if key in st.query_params:
                del st.query_params[key]
        return True

    st.session_state.pop("auth_user", None)
    st.session_state.profile_backend_loaded = False
    st.session_state.profile_user_id = None
    if st.session_state.get("_auth_user_id") is not None:
        st.session_state.chat_history = []
        st.session_state.pending_question = None
        st.session_state.account_page = None
        st.session_state._auth_user_id = None
    error = backend_error or st.query_params.get("auth_error", "")
    if backend_error:
        query_page = "unavailable"
    notice = st.query_params.get("auth_notice", "")
    reset_token = st.query_params.get("token", "") if query_page == "reset" else ""
    document, height = auth_pages.render(
        query_page,
        API_BASE_URL,
        "dark" if st.session_state.dark_mode else "light",
        error=error,
        notice=notice,
        reset_token=reset_token,
        smtp_available=bool(settings.SMTP_HOST and settings.SMTP_FROM),
        csrf_cookie=settings.AUTH_CSRF_COOKIE,
    )
    auth_parent_background = "#0D1728" if st.session_state.dark_mode else "#F3F6FB"
    st.markdown(
        f"""<style>
        [data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stDecoration"],
        [data-testid="stStatusWidget"], #MainMenu, footer {{ display:none !important; }}
        [data-testid="stAppViewContainer"] {{ background:{auth_parent_background}; }}
        [data-testid="stMainBlockContainer"] {{ max-width:none!important; padding:0!important; }}
        [data-testid="stVerticalBlock"] {{ gap:0!important; }}
        iframe.stIFrame {{ display:block; width:100%!important; border:0; }}
        </style>""",
        unsafe_allow_html=True,
    )
    components.html(document, height=height, scrolling=query_page != "landing")
    st.stop()


def load_persisted_profile():
    """Load the backend profile once per Streamlit browser session."""
    if st.session_state.get("profile_backend_loaded"):
        return

    try:
        response = api_request("GET", "/profile", timeout=3)
        response.raise_for_status()
        profile = response.json()
        for field in ("name", "email", "department", "job_title"):
            if isinstance(profile.get(field), str):
                state_key = "profile_name" if field == "name" else f"profile_{field}"
                st.session_state[state_key] = profile[field]
        st.session_state.profile_backend_loaded = True
        st.session_state.profile_backend_error = ""
    except (requests.exceptions.RequestException, ValueError) as error:
        # Keep the existing session defaults usable while the API is offline.
        st.session_state.profile_backend_error = str(error)


render_auth_flow()
if pending_profile_page in PROFILE_PAGE_NAMES:
    st.session_state.account_page = pending_profile_page
load_persisted_profile()


def clear_account_page():
    st.session_state.account_page = None


# =========================================================
# THEME CONFIGURATION
# =========================================================

if st.session_state.dark_mode:
    theme = {
        "background": "#101B2D",
        "sidebar": "#0B1424",
        "card": "#17263B",
        "card_alt": "#1D3049",
        "text": "#F1F5F9",
        "muted": "#B5C2D2",
        "accent": "#6D8FFF",
        "accent_hover": "#8AA5FF",
        "border": "#304158",
        "input": "#17263B",
        "status_online": "#62D896",
        "status_offline": "#FF7777",
    }
else:
    theme = {
        "background": "#F4F7FB",
        "sidebar": "#142B4A",
        "card": "#FFFFFF",
        "card_alt": "#EDF2FA",
        "text": "#172B4D",
        "muted": "#64748B",
        "accent": "#3157C8",
        "accent_hover": "#2445A8",
        "border": "#DFE6F0",
        "input": "#FFFFFF",
        "status_online": "#16834A",
        "status_offline": "#D14343",
    }


# =========================================================
# CUSTOM CSS
# IMPORTANT: CSS braces inside this f-string use {{ and }}
# =========================================================

st.markdown(
    f"""
    <style>

    :root {{
        --bg: {theme["background"]};
        --sidebar: {theme["sidebar"]};
        --card: {theme["card"]};
        --card-alt: {theme["card_alt"]};
        --text: {theme["text"]};
        --muted: {theme["muted"]};
        --accent: {theme["accent"]};
        --accent-hover: {theme["accent_hover"]};
        --border: {theme["border"]};
        --input: {theme["input"]};
        --status-online: {theme["status_online"]};
        --status-offline: {theme["status_offline"]};
    }}

    .stApp, [data-testid="stMain"] {{
        background: var(--bg);
        color: var(--text);
    }}

    [data-testid="stHeader"] {{
        background: var(--bg) !important;
        height: 2.5rem;
        z-index: 1000;
        border-bottom: 0 !important;
        box-shadow: none !important;
    }}

    .block-container {{
        position: relative;
        padding-top: 1rem !important;
        padding-bottom: 2rem !important;
        padding-left: 2rem !important;
        padding-right: 2rem !important;
        max-width: 1450px;
        overflow: visible !important;
    }}

    .stApp p,
    .stApp label,
    .stApp li,
    .stApp span,
    .stApp h1,
    .stApp h2,
    .stApp h3,
    .stApp h4,
    .stApp strong {{
        color: var(--text);
    }}

    .stApp [data-testid="stCaptionContainer"],
    .stApp [data-testid="stCaptionContainer"] p {{
        color: var(--muted) !important;
    }}

    /* SIDEBAR */

    [data-testid="stSidebar"],
    [data-testid="stSidebar"] > div:first-child {{
        background: var(--sidebar);
        border-right: 1px solid var(--border);
    }}

    [data-testid="stSidebar"]:not([data-collapsed="true"]) {{
        width: 250px !important;
        min-width: 250px !important;
        max-width: 250px !important;
        flex: 0 0 250px !important;
    }}

    [data-testid="stSidebar"][data-collapsed="true"] {{
        width: 0 !important;
        min-width: 0 !important;
        max-width: 0 !important;
        flex: 0 0 0 !important;
    }}

    [data-testid="stSidebar"] [data-testid="stSidebarContent"] {{
        padding-top: 0 !important;
    }}

    [data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {{
        padding-top: 20px !important;
    }}

    [data-testid="stSidebar"] [data-testid="stSidebarHeader"] {{
        position: absolute !important;
        top: 0 !important;
        right: 0 !important;
        width: 100% !important;
        height: 0 !important;
        min-height: 0 !important;
        padding: 0 !important;
        overflow: visible !important;
        z-index: 2 !important;
    }}

    [data-testid="stSidebar"] [data-testid="stLogoSpacer"] {{
        display: none !important;
    }}

    [data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] {{
        position: absolute !important;
        top: 8px !important;
        right: 8px !important;
        z-index: 1002 !important;
        visibility: visible !important;
        opacity: 1 !important;
        pointer-events: auto !important;
    }}

    [data-testid="stSidebarCollapsedControl"],
    [data-testid="stExpandSidebarButton"] {{
        display: flex !important;
        visibility: visible !important;
        opacity: 1 !important;
        pointer-events: auto !important;
        z-index: 1002 !important;
    }}

    [data-testid="stSidebarUserContent"] > div > [data-testid="stVerticalBlock"] {{
        gap: 8px !important;
    }}

    [data-testid="stSidebar"] p,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] span,
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3 {{
        color: #FFFFFF !important;
    }}

    [data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {{
        color: #CBD5E1 !important;
    }}

    .sidebar-brand {{
        display: flex;
        align-items: center;
        gap: 10px;
        font-size: 32px;
        font-family: Sora, Inter, "Segoe UI", sans-serif;
        font-weight: 700;
        letter-spacing: -0.03em;
        color: #FFFFFF !important;
        line-height: 1.05;
        margin: 0 0 3px;
    }}

    .sidebar-brand img {{
        display: block;
        flex: 0 0 34px;
        width: 34px;
        height: 34px;
        object-fit: contain;
    }}

    .sidebar-subtitle {{
        color: #CBD5E1 !important;
        font-size: 12px;
        font-weight: 550;
        letter-spacing: 0.3px;
        line-height: 1.4;
    }}

    .sidebar-section {{
        color: #94A9C5 !important;
        font-size: 12px;
        font-weight: 550;
        letter-spacing: 0;
        margin-top: 20px;
        margin-bottom: 7px;
    }}

    [data-testid="stSidebar"] [class*="st-key-ree_nav_"] {{
        margin: 0 !important;
        padding: 0 !important;
    }}

    [data-testid="stSidebar"] [class*="st-key-ree_nav_"] button {{
        width: 100% !important;
        background: transparent;
        border-radius: 8px;
        border: 1px solid transparent !important;
        color: #E8EEF8 !important;
        min-height: 40px !important;
        padding: 8px 11px !important;
        margin: 1px 0 !important;
        display: flex !important;
        justify-content: flex-start !important;
        align-items: center !important;
        gap: 11px !important;
        box-shadow: none !important;
        transition: background 0.2s ease;
    }}

    [data-testid="stSidebar"] [class*="st-key-ree_nav_"] button:hover {{
        background: rgba(255,255,255,0.10);
        border-color: transparent !important;
    }}

    [data-testid="stSidebar"] [class*="st-key-ree_nav_"] button > div {{
        width: 100% !important;
        display: flex !important;
        flex-direction: row !important;
        justify-content: flex-start !important;
        align-items: center !important;
        gap: 11px !important;
    }}

    [data-testid="stSidebar"] [class*="st-key-ree_nav_"] button [data-testid="stIconMaterial"] {{
        width: 20px !important;
        min-width: 20px !important;
        height: 20px !important;
        font-size: 19px !important;
        color: #D6E0F0 !important;
    }}

    [data-testid="stSidebar"] [class*="st-key-ree_nav_"] button [data-testid="stMarkdownContainer"],
    [data-testid="stSidebar"] [class*="st-key-ree_nav_"] button p {{
        width: auto !important;
        flex: 1 1 auto !important;
        text-align: left !important;
        margin: 0 !important;
    }}

    [data-testid="stSidebar"] [class*="st-key-ree_nav_"] button p {{
        color: #F4F7FB !important;
        font-size: 14px;
        font-weight: 550;
        line-height: 1.35;
    }}

    .st-key-ree_nav_{active_nav_slug} button {{
        background: rgba(89, 132, 235, 0.22) !important;
        border-color: rgba(145, 175, 245, 0.16) !important;
    }}

    [data-testid="stSidebar"] .sidebar-divider {{
        height: 1px;
        background: rgba(203, 213, 225, 0.18);
        margin: 13px 0 12px;
    }}

    [data-testid="stSidebar"] [data-testid="stCheckbox"] {{
        width: 100% !important;
        padding: 7px 10px !important;
        margin: 0 !important;
        border: 1px solid rgba(203, 213, 225, 0.18);
        border-radius: 9px;
        background: rgba(255,255,255,0.045);
        box-sizing: border-box !important;
    }}

    [data-testid="stSidebar"] .st-key-sidebar_dark_mode {{
        width: 100% !important;
    }}

    [data-testid="stSidebar"] [data-testid="stCheckbox"] label {{
        width: 100% !important;
        display: flex !important;
        flex-direction: row-reverse !important;
        justify-content: space-between !important;
        align-items: center !important;
        gap: 12px !important;
        margin: 0 !important;
    }}

    [data-testid="stSidebar"] [data-testid="stCheckbox"] [data-testid="stWidgetLabel"] p {{
        font-size: 13px !important;
        font-weight: 550 !important;
        color: #F4F7FB !important;
    }}

    [data-testid="stSidebar"] [data-testid="stCheckbox"] label > div:first-of-type {{
        width: 34px !important;
        min-width: 34px !important;
        height: 19px !important;
        border: 1px solid rgba(203, 213, 225, 0.42) !important;
        border-radius: 999px !important;
        background: rgba(255,255,255,0.18) !important;
        box-sizing: border-box !important;
        transition: background 0.18s ease, border-color 0.18s ease !important;
    }}

    [data-testid="stSidebar"] [data-testid="stCheckbox"] label > div:first-of-type > div {{
        width: 13px !important;
        height: 13px !important;
        border-radius: 50% !important;
        background: #FFFFFF !important;
        box-shadow: 0 1px 3px rgba(0,0,0,0.24) !important;
        transform: translateX(1px) !important;
        transition: transform 0.18s ease !important;
    }}

    [data-testid="stSidebar"] [data-testid="stCheckbox"][data-selected="true"] label > div:first-of-type {{
        border-color: #8EABFF !important;
        background: #5278DE !important;
    }}

    [data-testid="stSidebar"] [data-testid="stCheckbox"][data-selected="true"] label > div:first-of-type > div {{
        transform: translateX(17px) !important;
    }}

    /* PAGE HEADINGS */

    .page-title {{
        display: block;
        box-sizing: border-box;
        height: auto;
        min-height: 0;
        max-width: calc(100% - 60px);
        color: var(--text) !important;
        font-size: 28px;
        font-weight: 700;
        line-height: 1.3;
        padding: 2px 0 3px;
        margin-top: 0;
        margin-bottom: 3px;
        overflow: visible;
        white-space: normal;
        overflow-wrap: anywhere;
    }}

    .page-subtitle {{
        max-width: calc(100% - 60px);
        box-sizing: border-box;
        color: var(--muted) !important;
        font-size: 14px;
        line-height: 1.55;
        margin-bottom: 12px;
    }}

    .section-title {{
        color: var(--text) !important;
        font-size: 20px;
        font-weight: 600;
        margin-top: 8px;
        margin-bottom: 8px;
    }}

    /* CARDS */

    .metric-card,
    .info-card,
    .document-row,
    .assistant-banner,
    .profile-card {{
        background: var(--card);
        border: 1px solid var(--border);
        border-radius: 12px;
        box-shadow: 0 2px 8px rgba(15, 35, 65, 0.035);
    }}

    .metric-card {{
        padding: 16px;
        min-height: 105px;
        height: 100%;
    }}

    .metric-label {{
        color: var(--muted) !important;
        font-size: 12px;
        font-weight: 550;
        letter-spacing: 0;
        line-height: 1.5;
    }}

    .metric-value {{
        color: var(--accent) !important;
        font-size: 30px;
        font-weight: 700;
        margin-top: 7px;
        overflow-wrap: anywhere;
    }}

    .metric-value.status-online {{ color: var(--status-online) !important; }}
    .metric-value.status-offline {{ color: var(--status-offline) !important; }}

    /* Dashboard-only metric cards */
    .dashboard-metric-card {{
        min-height: 92px;
        height: auto;
        padding: 10px 13px;
        background: var(--card);
        border: 1px solid var(--border);
        border-radius: 12px;
        box-shadow: 0 2px 8px rgba(15, 35, 65, 0.035);
    }}

    .dashboard-metric-heading {{
        display: flex;
        align-items: center;
        gap: 9px;
        margin-bottom: 4px;
    }}

    .dashboard-metric-icon {{
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 25px;
        height: 25px;
        flex: 0 0 25px;
        border-radius: 8px;
        background: var(--card-alt);
        color: var(--accent) !important;
    }}

    .dashboard-metric-icon span {{
        color: var(--accent) !important;
        font-size: 18px;
        line-height: 1;
    }}

    .dashboard-metric-icon svg {{
        display: block;
        width: 18px;
        height: 18px;
    }}

    .dashboard-metric-card .metric-label {{ margin: 0; }}
    .dashboard-metric-card .metric-value {{
        display: flex;
        align-items: center;
        gap: 8px;
        margin-top: 0;
        font-size: 30px;
    }}

    .dashboard-metric-card .metric-description {{
        margin-top: 3px;
        font-size: 12px;
    }}

    .dashboard-status-dot {{
        display: inline-block;
        width: 9px;
        height: 9px;
        flex: 0 0 9px;
        border-radius: 50%;
        background: currentColor;
        box-shadow: 0 0 0 3px color-mix(in srgb, currentColor 15%, transparent);
    }}

    .dashboard-metric-card .metric-value.status-online .dashboard-status-dot {{
        background: var(--status-online) !important;
        box-shadow: 0 0 0 3px color-mix(in srgb, var(--status-online) 16%, transparent);
    }}

    .dashboard-metric-card .metric-value.status-offline .dashboard-status-dot {{
        background: var(--status-offline) !important;
        box-shadow: 0 0 0 3px color-mix(in srgb, var(--status-offline) 16%, transparent);
    }}

    /* Dashboard welcome panel and quick actions */
    .st-key-dashboard_welcome {{
        background: var(--card);
        border: 1px solid var(--border);
        border-left: 5px solid var(--accent);
        border-radius: 12px;
        padding: 15px 17px !important;
        margin: 10px 0 8px;
        box-shadow: 0 2px 8px rgba(15, 35, 65, 0.025);
    }}

    .st-key-dashboard_welcome [data-testid="stVerticalBlock"] {{ gap: 7px !important; }}
    .st-key-dashboard_welcome .welcome-heading {{
        font-size: 20px;
        line-height: 1.3;
        margin: 0 0 3px;
    }}
    .st-key-dashboard_welcome .welcome-description {{
        font-size: 13px;
        line-height: 1.55;
        margin: 0;
    }}
    .st-key-dashboard_welcome .stButton button {{
        min-height: 36px !important;
        padding: 6px 12px !important;
        border-radius: 8px !important;
        box-shadow: none !important;
    }}
    .st-key-dashboard_welcome .stButton button > div {{
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 8px !important;
    }}

    .st-key-dashboard_action_ask_ai button,
    .st-key-dashboard_action_ask_ai button p,
    .st-key-dashboard_action_ask_ai button [data-testid="stIconMaterial"] {{
        color: #FFFFFF !important;
    }}

    .st-key-dashboard_action_upload_documents button {{
        background: var(--card-alt) !important;
        border: 1px solid var(--border) !important;
        color: var(--text) !important;
    }}

    .st-key-dashboard_action_upload_documents button p,
    .st-key-dashboard_action_upload_documents button [data-testid="stIconMaterial"] {{
        color: var(--text) !important;
    }}

    /* Dashboard module cards are buttons so the whole card is clickable. */
    [class*="st-key-dashboard_module_"] .stButton button {{
        width: 100% !important;
        min-height: 104px !important;
        height: 100% !important;
        box-sizing: border-box !important;
        padding: 12px 14px !important;
        display: flex !important;
        align-items: flex-start !important;
        justify-content: flex-start !important;
        gap: 12px !important;
        text-align: left !important;
        white-space: normal !important;
        background: var(--card) !important;
        border: 1px solid var(--border) !important;
        border-radius: 12px !important;
        color: var(--text) !important;
        box-shadow: 0 2px 8px rgba(15, 35, 65, 0.035) !important;
        transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease, background 0.18s ease !important;
    }}

    [class*="st-key-dashboard_module_"] .stButton button:hover {{
        background: var(--card-alt) !important;
        border-color: var(--accent) !important;
        color: var(--text) !important;
        transform: translateY(-2px);
        box-shadow: 0 7px 18px rgba(15, 35, 65, 0.10) !important;
    }}

    [class*="st-key-dashboard_module_"] .stButton button:focus {{
        color: var(--text) !important;
        border-color: var(--accent) !important;
        box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 22%, transparent) !important;
    }}

    [class*="st-key-dashboard_module_"] .stButton button > div {{
        width: 100% !important;
        display: flex !important;
        align-items: flex-start !important;
        justify-content: flex-start !important;
        gap: 12px !important;
        white-space: normal !important;
        text-align: left !important;
    }}

    [class*="st-key-dashboard_module_"] .stButton button [data-testid="stIconMaterial"] {{
        width: 20px !important;
        min-width: 20px !important;
        height: 20px !important;
        margin-top: 1px !important;
        color: var(--accent) !important;
        font-size: 19px !important;
    }}

    [class*="st-key-dashboard_module_"] .stButton button [data-testid="stMarkdownContainer"] {{
        flex: 1 1 auto !important;
        min-width: 0 !important;
        text-align: left !important;
        white-space: normal !important;
    }}

    [class*="st-key-dashboard_module_"] .stButton button p {{
        color: var(--muted) !important;
        font-size: 12px !important;
        font-weight: 450 !important;
        line-height: 1.45 !important;
        margin: 0 !important;
        text-align: left !important;
        white-space: normal !important;
    }}

    [class*="st-key-dashboard_module_"] .stButton button strong {{
        display: block;
        color: var(--text) !important;
        font-size: 15px;
        font-weight: 700;
        line-height: 1.35;
        margin-bottom: 3px;
    }}

    .metric-description {{
        color: var(--muted) !important;
        font-size: 11px;
        margin-top: 5px;
    }}

    .welcome-panel {{
        background: var(--card);
        border: 1px solid var(--border);
        border-left: 5px solid var(--accent);
        border-radius: 12px;
        padding: 18px;
        margin: 16px 0;
    }}

    .welcome-heading {{
        font-size: 20px;
        font-weight: 600;
        color: var(--text) !important;
        margin-bottom: 8px;
    }}

    .welcome-description,
    .info-card-description,
    .account-description {{
        color: var(--muted) !important;
        font-size: 14px;
        line-height: 1.55;
    }}

    .info-card {{
        padding: 16px;
        min-height: 125px;
        height: 100%;
    }}

    .info-card-heading {{
        color: var(--text) !important;
        font-size: 16px;
        font-weight: 600;
        margin-bottom: 10px;
    }}

    .document-row {{
        padding: 15px;
        margin-bottom: 9px;
        overflow-wrap: anywhere;
        box-shadow: none;
    }}

    .document-name {{
        color: var(--text) !important;
        font-size: 14px;
        font-weight: 650;
        line-height: 1.6;
        overflow-wrap: anywhere;
    }}

    .document-type {{
        color: var(--muted) !important;
        font-size: 11px;
        font-weight: 600;
        margin-top: 5px;
    }}

    .readiness-row {{
        display: grid;
        grid-template-columns: minmax(110px, 1fr) auto;
        gap: 3px 12px;
        align-items: center;
        padding: 8px 10px;
        margin-bottom: 6px;
        border: 1px solid var(--border);
        border-radius: 8px;
        background: var(--card);
        font-size: 13px;
    }}
    .readiness-row small {{
        grid-column: 1 / -1;
        color: var(--muted);
        font-size: 11px;
        overflow-wrap: anywhere;
    }}
    .document-table-wrap {{ overflow-x: auto; }}
    .document-preview {{
        max-height: 340px;
        overflow: auto;
        padding: 12px;
        border: 1px solid var(--border);
        border-radius: 9px;
        background: var(--card);
    }}

    .assistant-banner {{
        padding: 16px;
        margin-bottom: 16px;
        box-shadow: none;
    }}

    .assistant-banner-title {{
        color: var(--text) !important;
        font-size: 16px;
        font-weight: 600;
    }}

    .assistant-banner-description {{
        color: var(--muted) !important;
        font-size: 14px;
        line-height: 1.55;
        margin-top: 7px;
    }}

    /* CHAT */

    [data-testid="stChatMessage"] {{
        background: var(--card);
        border: 1px solid var(--border);
        border-radius: 12px;
        padding: 15px;
        margin-bottom: 12px;
    }}

    [data-testid="stChatMessage"] p {{
        line-height: 1.75;
        overflow-wrap: anywhere;
    }}

    [data-testid="stChatInput"] {{
        border: 1px solid var(--border);
        border-radius: 12px;
    }}

    [data-testid="stChatInput"] textarea {{
        color: var(--text) !important;
    }}

    /* INPUTS */

    .stTextInput input,
    .stTextArea textarea,
    .stSelectbox div[data-baseweb="select"],
    .stMultiSelect div[data-baseweb="select"] {{
        background: var(--input) !important;
        color: var(--text) !important;
        border-color: var(--border) !important;
    }}

    .stTextInput input::placeholder,
    .stTextArea textarea::placeholder,
    [data-testid="stChatInput"] textarea::placeholder {{
        color: var(--muted) !important;
        opacity: 0.9;
    }}

    [data-testid="stFileUploader"] {{
        background: var(--card);
        border: 1px dashed var(--accent);
        border-radius: 12px;
        padding: 12px;
    }}

    [data-testid="stFileUploader"] section {{
        background: var(--card);
    }}

    /* BUTTONS */

    .stButton > button {{
        background: var(--accent);
        color: #FFFFFF !important;
        border: 1px solid var(--accent);
        border-radius: 8px;
        min-height: 40px;
        font-weight: 650;
        transition: all 0.2s ease;
    }}

    .stButton > button:hover {{
        background: var(--accent-hover);
        color: #FFFFFF !important;
        border-color: var(--accent-hover);
    }}

    .stButton > button:focus {{
        color: #FFFFFF !important;
        border-color: var(--accent);
        box-shadow: 0 0 0 2px rgba(49, 87, 200, 0.2);
    }}

    [data-testid="stMetric"] {{
        background: var(--card);
        border: 1px solid var(--border);
        border-radius: 10px;
        padding: 14px;
    }}

    [data-testid="stMetricLabel"] {{
        color: var(--muted) !important;
    }}

    [data-testid="stMetricValue"] {{
        color: var(--text) !important;
    }}

    [data-testid="stAlert"] {{
        border-radius: 10px;
        border: 1px solid var(--border) !important;
        background: var(--card-alt) !important;
        color: var(--text) !important;
    }}

    [data-testid="stAlertContainer"],
    [data-testid^="stAlertContent"] {{
        background: var(--card-alt) !important;
        color: var(--text) !important;
    }}

    [data-testid="stAlert"] p,
    [data-testid="stAlert"] [data-testid="stMarkdownContainer"],
    [data-testid="stAlertContainer"] p {{
        color: var(--text) !important;
    }}

    [data-testid="stDataFrame"] {{
        border: 1px solid var(--border);
        border-radius: 10px;
    }}

    [data-testid="stExpander"] {{
        background: var(--card);
        border: 1px solid var(--border);
        border-radius: 10px;
    }}

    /* PROFILE / ACCOUNT */
    [data-testid="stDeployButton"],
    [data-testid="stAppDeployButton"], .stDeployButton,
    [data-testid="stMainMenu"], #MainMenu {{
        display: none !important;
    }}
    .st-key-ree_profile_trigger {{
        position: absolute !important;
        top: 8px !important;
        right: clamp(12px, 2vw, 24px) !important;
        width: 40px !important;
        height: 40px !important;
        z-index: 1002 !important;
        overflow: visible !important;
    }}
    .st-key-ree_profile_trigger [data-testid="stPopover"] {{
        width: 40px !important;
        overflow: visible !important;
    }}
    .st-key-ree_profile_trigger [data-testid="stPopover"] button {{
        position: relative !important;
        width: 40px !important;
        min-width: 40px !important;
        height: 40px !important;
        min-height: 40px !important;
        border-radius: 50% !important;
        background: var(--accent) !important;
        border: none !important;
        outline: none !important;
        color: white !important;
        box-sizing: border-box !important;
        padding: 0 !important;
        line-height: 1 !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 0 !important;
    }}
    .st-key-ree_profile_trigger [data-testid="stPopover"] button > div,
    .st-key-ree_profile_trigger [data-testid="stPopover"] button [data-testid="stMarkdownContainer"] {{
        width: 100% !important;
        height: 100% !important;
        min-height: 0 !important;
        flex: 1 1 100% !important;
        box-sizing: border-box !important;
        padding: 0 !important;
        margin: 0 !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        text-align: center !important;
        line-height: 1 !important;
    }}
    .st-key-ree_profile_trigger [data-testid="stPopover"] button > div > div:first-child,
    .st-key-ree_profile_trigger [data-testid="stPopover"] button > div > div:first-child > span {{
        width: 100% !important;
        height: 100% !important;
        min-width: 0 !important;
        min-height: 0 !important;
        flex: 1 1 100% !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
    }}
    .st-key-ree_profile_trigger [data-testid="stPopover"] button > div > div:last-child {{
        display: none !important;
    }}
    .st-key-ree_profile_trigger [data-testid="stPopover"] button p {{
        color: white !important;
        width: 100% !important;
        height: 100% !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        flex: 1 1 auto !important;
        box-sizing: border-box !important;
        margin: 0 !important;
        padding: 0 !important;
        font-size: 16px !important;
        line-height: 1 !important;
        text-align: center !important;
        font-weight: 700 !important;
    }}
    .st-key-ree_profile_trigger [data-testid="stPopover"] button svg,
    .st-key-ree_profile_trigger [data-testid="stPopover"] button [data-testid="stIconMaterial"] {{
        display: none !important;
    }}
    [data-baseweb="popover"]:has(.ree-profile-header),
    [data-testid="stPopoverBody"]:has(.ree-profile-header) {{
        width: 276px !important;
        min-width: 0 !important;
        max-width: calc(100vw - 24px) !important;
        box-sizing: border-box !important;
        background: var(--card) !important;
    }}
    [data-testid="stPopoverBody"]:has(.ree-profile-header) {{
        padding: 14px !important;
    }}
    [data-testid="stPopoverBody"]:has(.ree-profile-header) [data-testid="stVerticalBlock"] {{
        gap: 1px !important;
    }}
    [data-testid="stPopoverBody"]:has(.ree-profile-header) button {{
        width: 100% !important;
        box-sizing: border-box !important;
        background: transparent !important;
        color: var(--text) !important;
        border: none !important;
        border-radius: 7px !important;
        min-height: 36px !important;
        padding: 5px 12px !important;
        display: flex !important;
        flex-direction: row !important;
        justify-content: flex-start !important;
        align-items: center !important;
        text-align: left !important;
        gap: 12px !important;
        box-shadow: none !important;
    }}
    /* Streamlit centers the button's inner content independently of the
       outer button. Force that wrapper to share one left-aligned row. */
    [data-testid="stPopoverBody"]:has(.ree-profile-header) button > div {{
        width: 100% !important;
        min-width: 0 !important;
        display: flex !important;
        flex: 1 1 auto !important;
        flex-direction: row !important;
        justify-content: flex-start !important;
        align-items: center !important;
        text-align: left !important;
        gap: 12px !important;
    }}
    [data-testid="stPopoverBody"]:has(.ree-profile-header) button [data-testid="stIconMaterial"],
    [data-testid="stPopoverBody"]:has(.ree-profile-header) button svg {{
        box-sizing: border-box !important;
        width: 20px !important;
        min-width: 20px !important;
        max-width: 20px !important;
        height: 20px !important;
        flex: 0 0 20px !important;
        margin: 0 !important;
        text-align: center !important;
    }}
    [data-testid="stPopoverBody"]:has(.ree-profile-header) button:hover {{
        background: var(--card-alt) !important;
    }}
    [data-testid="stPopoverBody"]:has(.ree-profile-header) .ree-profile-menu-link {{
        display: flex !important;
        align-items: center !important;
        gap: 12px !important;
        width: 100% !important;
        min-height: 36px !important;
        box-sizing: border-box !important;
        padding: 7px 8px !important;
        border-radius: 7px !important;
        color: var(--text) !important;
        font-size: 13px !important;
        line-height: 1.4 !important;
        text-decoration: none !important;
        text-align: left !important;
    }}
    [data-testid="stPopoverBody"]:has(.ree-profile-header) .ree-profile-menu-link:hover {{
        background: var(--card-alt) !important;
    }}
    .ree-profile-menu-icon {{
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 20px;
        min-width: 20px;
        height: 20px;
        font-family: "Material Symbols Rounded";
        font-size: 20px;
        font-feature-settings: "liga";
        line-height: 1;
    }}
    [data-testid="stPopoverBody"]:has(.ree-profile-header) .ree-profile-menu-signout {{
        color: #DC2626 !important;
    }}
    .ree-profile-menu-signout .ree-profile-menu-icon {{ color: #DC2626 !important; }}
    [data-testid="stPopoverBody"]:has(.ree-profile-header) button [data-testid="stMarkdownContainer"],
    [data-testid="stPopoverBody"]:has(.ree-profile-header) button p {{
        width: auto !important;
        min-width: 0 !important;
        flex: 1 1 auto !important;
        display: block !important;
        text-align: left !important;
        margin: 0 !important;
    }}
    [data-testid="stPopoverBody"]:has(.ree-profile-header) .st-key-ree_sign_out button,
    [data-testid="stPopoverBody"]:has(.ree-profile-header) .st-key-ree_sign_out button p {{
        color: #DC2626 !important;
    }}
    .ree-profile-header {{
        display: flex;
        align-items: center;
        gap: 10px;
        padding: 4px 4px 12px;
        border-bottom: 1px solid var(--border);
        margin-bottom: 4px;
    }}
    .ree-profile-header .profile-avatar {{
        box-sizing: border-box;
        width: 40px;
        height: 40px;
        min-width: 40px;
        min-height: 40px;
        flex: 0 0 40px;
        margin: 0;
        font-size: 16px;
    }}
    .ree-profile-header .profile-name {{
        font-size: 14px;
        overflow-wrap: anywhere;
    }}
    .ree-profile-header .profile-role {{
        font-size: 11px;
        overflow-wrap: anywhere;
    }}
    .ree-profile-header .profile-email {{
        color: var(--muted) !important;
        font-size: 11px;
        overflow-wrap: anywhere;
    }}

    .profile-card {{
        padding: 18px;
        margin-bottom: 12px;
        box-shadow: none;
    }}

    .profile-avatar {{
        box-sizing: border-box;
        width: 52px;
        height: 52px;
        min-width: 52px;
        min-height: 52px;
        flex: 0 0 52px;
        border-radius: 50%;
        background: var(--accent);
        color: #FFFFFF !important;
        padding: 0 !important;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 22px;
        font-weight: 800;
        line-height: 1 !important;
        text-align: center;
        margin-bottom: 12px;
    }}

    .profile-name {{
        color: var(--text) !important;
        font-size: 19px;
        font-weight: 750;
    }}

    .profile-role {{
        color: var(--muted) !important;
        font-size: 12px;
        margin-top: 4px;
    }}

    /* Shared profile-section layout */
    .st-key-profile_page {{
        width: 100% !important;
        max-width: 850px !important;
        margin-right: auto !important;
    }}

    .st-key-profile_page > [data-testid="stVerticalBlock"] {{
        gap: 12px !important;
    }}

    .st-key-profile_page .page-title {{
        margin: 0 0 2px;
    }}

    .st-key-profile_page .page-subtitle {{
        margin-bottom: 8px;
        line-height: 1.55;
    }}

    .st-key-profile_form_card,
    .st-key-profile_appearance_card {{
        width: 100% !important;
        max-width: 850px !important;
        padding: 18px !important;
        background: var(--card) !important;
        border: 1px solid var(--border) !important;
        border-radius: 12px !important;
        box-shadow: 0 2px 8px rgba(15, 35, 65, 0.035);
    }}

    .theme-preview-grid {{
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 10px;
        margin: 8px 0 2px;
    }}
    .theme-preview {{
        min-height: 72px;
        padding: 10px;
        border: 1px solid var(--border);
        border-radius: 9px;
        display: grid;
        grid-template-columns: 28px 1fr;
        gap: 2px 9px;
        align-items: center;
        font-size: 13px;
    }}
    .theme-preview.selected {{ border: 2px solid var(--accent); padding: 9px; }}
    .theme-preview span {{ grid-column: 2; color: var(--muted); font-size: 11px; }}
    .theme-preview-light {{ color: #172B4D; background: #F4F7FB; }}
    .theme-preview-dark {{ color: #F1F5F9; background: #101B2D; }}
    .theme-preview-bar {{ grid-row: 1 / span 2; height: 40px; border-radius: 5px; background: var(--accent); }}

    .st-key-profile_form_card > [data-testid="stVerticalBlock"],
    .st-key-profile_appearance_card > [data-testid="stVerticalBlock"] {{
        gap: 10px !important;
    }}

    .profile-summary {{
        display: flex;
        align-items: center;
        gap: 12px;
        padding-bottom: 13px;
        margin-bottom: 1px;
        border-bottom: 1px solid var(--border);
    }}

    .profile-summary .profile-avatar {{
        flex: 0 0 44px;
        width: 44px;
        height: 44px;
        min-width: 44px;
        min-height: 44px;
        margin: 0;
        font-size: 18px;
    }}

    .profile-summary-copy {{ flex: 1 1 auto; min-width: 0; }}
    .profile-summary-note {{ color: var(--muted); font-size: 11px; }}
    .profile-form-title {{ color: var(--text); font-size: 16px; font-weight: 600; margin-top: 2px; }}
    .profile-form-subtitle {{ color: var(--muted); font-size: 12px; margin-top: -5px; }}

    .st-key-profile_form_card [data-testid="stTextInput"] input {{
        min-height: 40px !important;
        height: 40px !important;
        border-radius: 8px !important;
    }}

    .st-key-profile_form_card [data-testid="stTextInput"] label {{
        margin-bottom: 4px !important;
        font-size: 12px !important;
        font-weight: 600 !important;
    }}

    .profile-field-error {{
        color: var(--status-offline) !important;
        font-size: 11px;
        line-height: 1.35;
        margin: -5px 0 2px;
    }}

    .profile-notice,
    .profile-note,
    .profile-empty-state {{
        padding: 9px 11px;
        border: 1px solid var(--border);
        border-radius: 8px;
        background: var(--card-alt);
        color: var(--muted) !important;
        font-size: 12px;
        line-height: 1.55;
    }}

    .profile-notice-success {{ color: var(--status-online) !important; }}
    .profile-notice-error {{ color: var(--status-offline) !important; }}
    .profile-notice-info {{ color: var(--text) !important; }}

    .st-key-profile_form_card [data-testid="stButton"] button,
    .st-key-profile_appearance_card [data-testid="stButton"] button {{
        width: auto !important;
        min-width: 104px !important;
        min-height: 36px !important;
        padding: 6px 11px !important;
        border-radius: 8px !important;
        font-size: 12px !important;
    }}

    .st-key-profile_appearance_card [role="radiogroup"] {{
        display: flex;
        gap: 14px;
        padding: 10px 12px;
        border: 1px solid var(--border);
        border-radius: 9px;
        background: var(--card-alt);
    }}

    .profile-section-card {{
        min-height: 122px;
        padding: 15px 16px;
        background: var(--card);
        border: 1px solid var(--border);
        border-radius: 11px;
        box-shadow: 0 2px 8px rgba(15, 35, 65, 0.025);
    }}

    .profile-section-heading {{
        display: flex;
        align-items: center;
        gap: 9px;
        margin-bottom: 10px;
        color: var(--text) !important;
        font-size: 16px;
        font-weight: 600;
    }}

    .profile-section-icon {{
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 26px;
        height: 26px;
        border-radius: 7px;
        background: var(--card-alt);
        color: var(--muted) !important;
        font-family: "Material Symbols Rounded";
        font-size: 18px;
        font-weight: normal;
        font-feature-settings: "liga";
        line-height: 1;
    }}

    .profile-section-copy {{
        color: var(--muted) !important;
        font-size: 12px;
        line-height: 1.65;
        overflow-wrap: anywhere;
    }}

    .profile-section-copy strong {{ color: var(--text) !important; }}
    .profile-status-online {{ color: var(--status-online) !important; font-weight: 650; }}
    .profile-status-offline {{ color: var(--status-offline) !important; font-weight: 650; }}
    .profile-help-list {{ margin: 0; padding-left: 18px; color: var(--muted); font-size: 12px; line-height: 1.8; }}
    .profile-help-list li {{ padding-left: 2px; }}
    .profile-section-card .profile-note {{ margin-top: 12px; }}
    .profile-history-summary {{ min-height: 0; }}

    .st-key-profile_page .stExpander {{
        background: var(--card) !important;
        border: 1px solid var(--border) !important;
        border-radius: 9px !important;
    }}

    .st-key-profile_page .app-footer {{
        margin-top: 18px;
        padding-top: 10px;
    }}

    @media (max-width: 700px) {{
        .block-container {{
            padding-left: 1rem !important;
            padding-right: 1rem !important;
        }}
        .page-title {{ font-size: 25px; }}
        .st-key-profile_page .page-title {{ font-size: 25px !important; }}
        .section-title {{ font-size: 18px; }}
        .dashboard-metric-card {{ min-height: 86px; }}
        [class*="st-key-dashboard_module_"] .stButton button {{ min-height: 112px !important; }}
        .st-key-profile_form_card,
        .st-key-profile_appearance_card {{ padding: 14px !important; }}
        .profile-summary-note {{ display: none; }}
        .st-key-ree_profile_trigger {{ right: 12px !important; }}
    }}

    .account-description {{
        margin-bottom: 16px;
    }}

    /* FOOTER */

    .app-footer {{
        border-top: 1px solid var(--border);
        margin-top: 35px;
        padding-top: 16px;
        color: var(--muted) !important;
        font-size: 11px;
        text-align: center;
    }}

    /* Global typography system */
    :root {{
        --font-ui: Inter, "Segoe UI", sans-serif;
        --font-size-body: 14px;
        --font-size-secondary: 12px;
        --font-size-page-heading: 28px;
        --font-size-section-heading: 20px;
        --font-size-card-heading: 16px;
        --font-size-metric: 30px;
    }}

    html,
    body,
    .stApp,
    .stApp *,
    [data-testid="stDataFrame"] *,
    .vega-embed *,
    .js-plotly-plot * {{
        font-family: var(--font-ui) !important;
        letter-spacing: normal;
        text-transform: none;
    }}

    /* Keep Material Symbols ligatures intact after the global font rule. */
    .stApp [data-testid="stIconMaterial"],
    .stApp .material-symbols-rounded,
    .stApp .material-symbols-outlined,
    .stApp .material-icons,
    .stApp .material-icons-outlined,
    .stApp .ree-profile-menu-icon,
    .stApp .profile-section-icon {{
        font-family: "Material Symbols Rounded" !important;
        font-feature-settings: "liga" !important;
        letter-spacing: normal !important;
    }}

    .stApp {{
        font-size: var(--font-size-body);
        line-height: 1.5;
    }}

    .stApp p,
    .stApp li,
    .stApp [data-testid="stMarkdownContainer"],
    .stApp [data-testid="stMarkdownContainer"] p,
    .stApp .welcome-description,
    .stApp .assistant-banner-description,
    .stApp .info-card-description,
    .stApp .profile-section-copy {{
        font-size: var(--font-size-body) !important;
        font-weight: 400 !important;
        line-height: 1.55 !important;
    }}

    .stApp h1 {{
        font-size: var(--font-size-page-heading) !important;
        font-weight: 700 !important;
        line-height: 1.25 !important;
        letter-spacing: normal !important;
    }}

    .stApp .section-title,
    .stApp h2 {{
        font-size: var(--font-size-section-heading) !important;
        font-weight: 600 !important;
        line-height: 1.35 !important;
        letter-spacing: normal !important;
    }}

    .stApp .info-card-heading,
    .stApp .assistant-banner-title,
    .stApp .profile-form-title,
    .stApp .profile-section-heading,
    .stApp [class*="st-key-dashboard_module_"] strong {{
        font-size: var(--font-size-card-heading) !important;
        font-weight: 600 !important;
        line-height: 1.4 !important;
        letter-spacing: normal !important;
    }}

    .stApp .metric-value,
    .stApp .dashboard-metric-card .metric-value {{
        font-size: var(--font-size-metric) !important;
        font-weight: 700 !important;
        line-height: 1.15 !important;
        letter-spacing: normal !important;
    }}

    .stApp button,
    .stApp button p,
    .stApp [role="button"],
    .stApp input,
    .stApp textarea,
    .stApp select,
    .stApp [data-testid="stWidgetLabel"],
    .stApp [data-testid="stWidgetLabel"] p,
    .stApp .ree-profile-menu-link {{
        font-size: var(--font-size-body) !important;
        line-height: 1.4 !important;
    }}

    .stApp .stButton button,
    .stApp [data-testid="stDownloadButton"] button {{
        min-height: 36px;
        border-radius: 8px !important;
        box-shadow: none;
    }}

    .stApp .stButton button[kind="primary"],
    .stApp .stButton button[kind="primary"] p,
    .stApp .stButton button[kind="primary"] [data-testid="stIconMaterial"] {{
        color: #FFFFFF !important;
    }}

    .stApp .stButton button > div {{ gap: 8px !important; }}

    .stApp .stTextInput input,
    .stApp .stSelectbox [data-baseweb="select"],
    .stApp .stMultiSelect [data-baseweb="select"],
    .stApp .stDateInput input,
    .stApp .stTimeInput input {{
        min-height: 40px;
        box-sizing: border-box;
        border-radius: 8px !important;
    }}

    .stApp [data-testid="stCaptionContainer"],
    .stApp [data-testid="stCaptionContainer"] p,
    .stApp .metric-label,
    .stApp .metric-description,
    .stApp .profile-role,
    .stApp .profile-summary-note,
    .stApp .profile-form-subtitle,
    .stApp .profile-note,
    .stApp .profile-field-error,
    .stApp .document-type,
    .stApp .app-footer,
    .stApp .sidebar-section,
    .stApp .sidebar-subtitle,
    .stApp [data-testid="stHelp"] {{
        font-size: var(--font-size-secondary) !important;
        line-height: 1.5 !important;
        font-weight: 400 !important;
        letter-spacing: normal !important;
    }}

    .stApp .profile-name {{
        font-size: var(--font-size-card-heading) !important;
        font-weight: 600 !important;
    }}

    .stApp [data-testid="stMetricLabel"] {{
        font-size: var(--font-size-secondary) !important;
        line-height: 1.5 !important;
    }}

    .stApp [data-testid="stMetricValue"] {{
        font-size: var(--font-size-metric) !important;
        font-weight: 700 !important;
        line-height: 1.15 !important;
    }}

    .stApp [data-testid="stSidebar"] [class*="st-key-ree_nav_"] button p,
    .stApp [data-testid="stSidebar"] [data-testid="stCheckbox"] label p {{
        font-size: var(--font-size-body) !important;
        line-height: 1.4 !important;
        font-weight: 500 !important;
    }}

    .stApp [data-testid="stChatMessage"],
    .stApp [data-testid="stChatMessage"] p,
    .stApp [data-testid="stChatInput"] textarea {{
        font-size: var(--font-size-body) !important;
        line-height: 1.55 !important;
        font-weight: 400 !important;
    }}

    .stApp [data-testid="stDataFrame"],
    .stApp [data-testid="stDataFrame"] *,
    .stApp .vega-embed text,
    .stApp .js-plotly-plot text,
    .stApp svg text {{
        font-family: var(--font-ui) !important;
    }}

    </style>
    """,
    unsafe_allow_html=True
)


# =========================================================
# WORKSPACE FUNCTIONS
# =========================================================

def active_document_folder():
    user = st.session_state.get("auth_user", {})
    if user.get("role") == "user" and user.get("id"):
        return str(user_workspace_service.workspace_paths(user["id"])["documents"])
    return DOCUMENT_FOLDER


def get_documents(document_folder=None):
    document_folder = document_folder or active_document_folder()
    if not os.path.exists(document_folder):
        return []

    return sorted([
        filename
        for filename in os.listdir(document_folder)
        if os.path.isfile(os.path.join(document_folder, filename))
        and os.path.splitext(filename)[1].lower() in SUPPORTED_SUFFIXES
    ])


def get_workspace_stats():
    user = st.session_state.get("auth_user", {})
    if user.get("role") == "user" and user.get("id"):
        return user_workspace_service.knowledge_stats(user["id"])

    documents = get_documents()
    chunk_count = 0

    if os.path.exists(METADATA_FILE):
        try:
            with open(METADATA_FILE, "r", encoding="utf-8") as file:
                chunks = json.load(file)

            if isinstance(chunks, (list, dict)):
                chunk_count = len(chunks)

        except (json.JSONDecodeError, OSError):
            chunk_count = 0

    return len(documents), chunk_count


def get_document_metadata(filename, document_folder=None):
    """Read display metadata from the stored file without opening its contents."""
    path = os.path.join(document_folder or active_document_folder(), filename)
    stat = os.stat(path)
    size = stat.st_size
    if size < 1024:
        size_label = f"{size} B"
    elif size < 1024 * 1024:
        size_label = f"{size / 1024:.1f} KB"
    else:
        size_label = f"{size / (1024 * 1024):.1f} MB"
    return {
        "name": filename,
        "type": os.path.splitext(filename)[1].lstrip(".").upper() or "File",
        "size": size_label,
        "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
    }


def render_readiness_details():
    report = st.session_state.get("backend_readiness", {})
    checks = report.get("checks", {})
    labels = {
        "fastapi": "FastAPI", "ollama": "Ollama", "model": "AI model",
        "embedding": "Embedding model", "faiss": "FAISS index", "sqlite": "SQLite",
    }
    if not checks:
        st.caption("Readiness details are unavailable. Refresh the status check.")
        return
    for key, label in labels.items():
        result = checks.get(key, {})
        ready = bool(result.get("ready"))
        state = "Online" if ready else "Offline"
        detail = result.get("detail", "No status detail returned.")
        if key == "faiss" and ready:
            user = st.session_state.get("auth_user", {})
            if user.get("role") == "user" and user.get("id"):
                _, private_chunks = user_workspace_service.knowledge_stats(user["id"])
                detail = f"{private_chunks} private knowledge chunks"
            else:
                detail = f"{result.get('vectors', 0)} vectors · {result.get('chunks', 0)} chunks"
        st.markdown(
            f'<div class="readiness-row"><span>{html.escape(label)}</span>'
            f'<span class="profile-status-text profile-status-{("online" if ready else "offline")}">'
            f'{state}</span><small>{html.escape(str(detail))}</small></div>',
            unsafe_allow_html=True,
        )


def check_backend():
    try:
        response = requests.get(
            f"{API_BASE_URL}/ready",
            timeout=(settings.READINESS_TIMEOUT_SECONDS * 2) + 1,
        )
        report = response.json()
        if isinstance(report.get("detail"), dict):
            report = report["detail"]
        st.session_state.backend_readiness = report
        return response.status_code == 200 and report.get("status") == "ready"

    except (requests.exceptions.RequestException, ValueError) as error:
        st.session_state.backend_readiness = {
            "status": "not_ready",
            "checks": {},
            "error": type(error).__name__,
        }
        return False


def render_page_heading(title, description):
    st.markdown(
        f"""
        <div class="page-title">{html.escape(title)}</div>
        <div class="page-subtitle">{html.escape(description)}</div>
        """,
        unsafe_allow_html=True
    )


def render_metric(label, value, description=""):
    status_class = ""
    if label.strip().casefold() in {"backend status", "backend"}:
        status_class = " status-online" if value == "Online" else " status-offline"

    st.markdown(
        f"""
        <div class="metric-card">
            <div class="metric-label">{html.escape(str(label))}</div>
            <div class="metric-value{status_class}">{html.escape(str(value))}</div>
            <div class="metric-description">{html.escape(str(description))}</div>
        </div>
        """,
        unsafe_allow_html=True
    )


def render_dashboard_metric(label, value, description, icon_svg, status=None):
    value_html = html.escape(str(value))
    status_class = ""
    if status:
        status_class = f" status-{status}"
        value_html = (
            f'<span class="dashboard-status-dot" aria-hidden="true"></span>'
            f"{value_html}"
        )

    st.markdown(
        f"""
        <div class="dashboard-metric-card">
            <div class="dashboard-metric-heading">
                <span class="dashboard-metric-icon" aria-hidden="true">{icon_svg}</span>
                <div class="metric-label">{html.escape(label)}</div>
            </div>
            <div class="metric-value{status_class}">{value_html}</div>
            <div class="metric-description">{html.escape(description)}</div>
        </div>
        """,
        unsafe_allow_html=True
    )


PROFILE_FORM_FIELDS = {
    "name": "Full name",
    "email": "Email address",
    "department": "Department",
    "job_title": "Job title",
}


def validate_profile_draft(draft):
    cleaned = {
        "name": str(draft.get("name", "")).strip(),
        "email": str(draft.get("email", "")).strip(),
        "department": str(draft.get("department", "")).strip(),
        "job_title": str(draft.get("job_title", "")).strip() or "User",
    }
    errors = {}

    if not cleaned["name"]:
        errors["name"] = "Full name is required."
    elif len(cleaned["name"]) < 2 or len(cleaned["name"]) > 50:
        errors["name"] = "Full name must contain 2 to 50 characters."

    if len(cleaned["email"]) > 254:
        errors["email"] = "Email address must be 254 characters or fewer."
    elif cleaned["email"] and not re.fullmatch(
        r"[^\s@]+@[^\s@]+\.[^\s@]+",
        cleaned["email"],
    ):
        errors["email"] = "Enter a valid email address."

    if len(cleaned["department"]) > 120:
        errors["department"] = "Department must be 120 characters or fewer."
    if len(cleaned["job_title"]) > 120:
        errors["job_title"] = "Job title must be 120 characters or fewer."

    return cleaned, errors


def clear_profile_field_error(field):
    errors = dict(st.session_state.get("profile_validation_errors", {}))
    errors.pop(field, None)
    st.session_state.profile_validation_errors = errors
    st.session_state.profile_form_notice = None


def cancel_profile_form():
    for field in PROFILE_FORM_FIELDS:
        st.session_state[f"profile_form_{field}"] = st.session_state.get(
            f"profile_{field}", ""
        )
    st.session_state.profile_validation_errors = {}
    st.session_state.profile_form_notice = ("info", "Unsaved changes were discarded.")


def save_profile_form():
    draft = {
        field: st.session_state.get(f"profile_form_{field}", "")
        for field in PROFILE_FORM_FIELDS
    }
    cleaned, errors = validate_profile_draft(draft)
    st.session_state.profile_validation_errors = errors
    st.session_state.profile_form_notice = None

    if errors:
        return

    current = {
        field: st.session_state.get(f"profile_{field}", "")
        for field in PROFILE_FORM_FIELDS
    }
    if cleaned == current:
        st.session_state.profile_form_notice = (
            "info",
            "There are no profile changes to save.",
        )
        return

    try:
        response = api_request(
            "PUT",
            "/profile",
            json=cleaned,
            timeout=5,
        )
        response.raise_for_status()
        profile = response.json()

        for field in PROFILE_FORM_FIELDS:
            value = profile[field]
            st.session_state[f"profile_{field}"] = value
            st.session_state[f"profile_form_{field}"] = value

        st.session_state.profile_backend_loaded = True
        st.session_state.profile_backend_error = ""
        st.session_state.profile_form_notice = ("success", "Profile changes saved.")
    except requests.exceptions.HTTPError as error:
        detail = "The backend rejected the profile changes."
        try:
            response_detail = error.response.json().get("detail")
            if isinstance(response_detail, str):
                detail = response_detail
            elif isinstance(response_detail, list):
                detail = "; ".join(
                    item.get("msg", "Invalid profile field")
                    for item in response_detail
                )
        except (AttributeError, ValueError):
            pass
        st.session_state.profile_form_notice = ("error", detail)
    except (requests.exceptions.RequestException, ValueError, KeyError):
        # Leave the draft widgets untouched so the user can retry.
        st.session_state.profile_form_notice = (
            "error",
            "Could not save profile changes. Your entered information is still here.",
        )


def apply_appearance_change():
    dark_mode = st.session_state.get("profile_appearance_choice") == "Dark"
    st.session_state.dark_mode = dark_mode
    st.session_state.sidebar_dark_mode = dark_mode
    st.session_state.profile_appearance_notice = (
        "success",
        f"{('Dark' if dark_mode else 'Light')} appearance applied for this session.",
    )


def cancel_appearance_change():
    current = "Dark" if st.session_state.dark_mode else "Light"
    st.session_state.profile_appearance_choice = current
    st.session_state.profile_appearance_notice = None


@st.dialog("Reset local session?")
def confirm_local_session_reset():
    st.write(
        "This clears the current browser session and chat history. "
        "Your saved profile and uploaded documents remain in the workspace."
    )
    confirm_col, cancel_col = st.columns(2)
    with confirm_col:
        if st.button(
            "Reset session",
            key="confirm_local_session_reset",
            type="primary",
            use_container_width=True,
        ):
            st.session_state.clear()
            st.rerun()
    with cancel_col:
        if st.button(
            "Cancel",
            key="cancel_local_session_reset",
            type="secondary",
            use_container_width=True,
        ):
            st.session_state.account_page = None
            st.rerun()


def render_document(document):
    extension = os.path.splitext(document)[1].upper()

    st.markdown(
        f"""
        <div class="document-row">
            <div class="document-name">📄 {html.escape(document)}</div>
            <div class="document-type">{html.escape(extension)} DOCUMENT</div>
        </div>
        """,
        unsafe_allow_html=True
    )


@st.dialog("Delete shared document?")
def confirm_delete_document(filename):
    st.warning(
        f"Remove {filename} from the shared workspace and rebuild the FAISS index? "
        "This only affects the administrator-managed shared workspace."
    )
    confirm_col, cancel_col = st.columns(2, gap="small")
    with confirm_col:
        if st.button("Delete Document", key="confirm_shared_document_delete", type="primary"):
            try:
                response = api_request("DELETE", f"/documents/{quote(filename, safe='')}", timeout=600)
                response.raise_for_status()
                st.success("Document removed and the shared index rebuilt.")
                st.rerun()
            except requests.exceptions.HTTPError as error:
                try:
                    detail = error.response.json().get("detail", "Document removal failed.")
                except (AttributeError, ValueError):
                    detail = "Document removal failed."
                st.error(detail)
            except requests.exceptions.RequestException:
                st.error("The document service is unavailable. No delete confirmation was returned.")
    with cancel_col:
        if st.button("Cancel", key="cancel_shared_document_delete", type="secondary"):
            st.rerun()


def render_footer():
    st.markdown(
        """
        <div class="app-footer">
            REE · Version 1.0.0
        </div>
        """,
        unsafe_allow_html=True
    )


# =========================================================
# ACCOUNT PAGES
# =========================================================

def show_account_profile():
    render_page_heading(
        "My Profile",
        "Manage the profile details shown in your REE workspace."
    )

    initials = profile_initials(st.session_state.profile_name)

    for field in PROFILE_FORM_FIELDS:
        widget_key = f"profile_form_{field}"
        if widget_key not in st.session_state:
            st.session_state[widget_key] = st.session_state.get(f"profile_{field}", "")

    with st.container(key="profile_form_card"):
        st.markdown(
            f"""
            <div class="profile-summary">
                <div class="profile-avatar">{html.escape(initials)}</div>
                <div class="profile-summary-copy">
                    <div class="profile-name">{html.escape(st.session_state.profile_name)}</div>
                    <div class="profile-role">{html.escape(st.session_state.profile_job_title)}</div>
                    <div class="profile-email">{html.escape(st.session_state.profile_email)}</div>
                </div>
                <div class="profile-summary-note">Authenticated account profile</div>
            </div>
            <div class="profile-form-title">Profile details</div>
            <div class="profile-form-subtitle">Fields marked required must be completed.</div>
            """,
            unsafe_allow_html=True,
        )

        errors = st.session_state.get("profile_validation_errors", {})
        left, right = st.columns(2, gap="medium")
        with left:
            st.text_input(
                "Full name *",
                key="profile_form_name",
                max_chars=50,
                on_change=clear_profile_field_error,
                args=("name",),
            )
            if errors.get("name"):
                st.markdown(
                    f'<div class="profile-field-error">{html.escape(errors["name"])}</div>',
                    unsafe_allow_html=True,
                )
        with right:
            st.text_input(
                "Email address",
                key="profile_form_email",
                max_chars=254,
                disabled=True,
                help="Account email is the sign-in identifier and cannot be changed here.",
            )
            if errors.get("email"):
                st.markdown(
                    f'<div class="profile-field-error">{html.escape(errors["email"])}</div>',
                    unsafe_allow_html=True,
                )

        left, right = st.columns(2, gap="medium")
        with left:
            st.text_input(
                "Department",
                key="profile_form_department",
                max_chars=120,
                on_change=clear_profile_field_error,
                args=("department",),
            )
            if errors.get("department"):
                st.markdown(
                    f'<div class="profile-field-error">{html.escape(errors["department"])}</div>',
                    unsafe_allow_html=True,
                )
        with right:
            st.text_input(
                "Job title",
                key="profile_form_job_title",
                max_chars=120,
                on_change=clear_profile_field_error,
                args=("job_title",),
            )
            if errors.get("job_title"):
                st.markdown(
                    f'<div class="profile-field-error">{html.escape(errors["job_title"])}</div>',
                    unsafe_allow_html=True,
                )

        draft = {
            field: st.session_state.get(f"profile_form_{field}", "")
            for field in PROFILE_FORM_FIELDS
        }
        cleaned, _ = validate_profile_draft(draft)
        current = {
            field: st.session_state.get(f"profile_{field}", "")
            for field in PROFILE_FORM_FIELDS
        }
        changed = cleaned != current

        notice = st.session_state.get("profile_form_notice")
        if notice:
            kind, message = notice
            st.markdown(
                f'<div class="profile-notice profile-notice-{kind}">{html.escape(message)}</div>',
                unsafe_allow_html=True,
            )

        save_col, cancel_col, _ = st.columns([1.15, 0.9, 5], gap="small")
        with save_col:
            st.button(
                "Save Changes",
                key="save_profile_changes",
                icon=":material/save:",
                type="primary",
                disabled=not changed,
                on_click=save_profile_form,
            )
        with cancel_col:
            st.button(
                "Cancel",
                key="cancel_profile_changes",
                icon=":material/close:",
                type="secondary",
                disabled=not changed,
                on_click=cancel_profile_form,
            )

    st.caption("Profile changes are saved by the REE backend and restored when you reopen the workspace.")


def show_account_settings():
    render_page_heading(
        "Account Settings",
        "Manage the profile and preferences for your authenticated account."
    )

    col1, col2 = st.columns(2, gap="medium")
    with col1:
        st.markdown(
            f"""
            <div class="profile-section-card">
                <div class="profile-section-heading"><span class="profile-section-icon">person</span>Profile</div>
                <div class="profile-section-copy"><strong>{html.escape(st.session_state.profile_name)}</strong><br>
                    {html.escape(st.session_state.profile_email or 'No email added')}<br>
                    {html.escape(st.session_state.profile_department or 'Department not set')} ·
                    {html.escape(st.session_state.profile_job_title or 'Job title not set')}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button(
            "Edit Profile",
            key="account_settings_edit_profile",
            icon=":material/edit:",
            type="secondary",
        ):
            st.session_state.account_page = "My Profile"
            st.rerun()

    with col2:
        appearance = "Dark" if st.session_state.dark_mode else "Light"
        backend = "Online" if check_backend() else "Offline"
        backend_class = "online" if backend == "Online" else "offline"
        st.markdown(
            f"""
            <div class="profile-section-card">
                <div class="profile-section-heading"><span class="profile-section-icon">tune</span>Workspace preferences</div>
                <div class="profile-section-copy">Appearance: {appearance}<br>
                    Backend: <span class="profile-status-text profile-status-{backend_class}">{backend}</span></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button(
            "Appearance",
            key="account_settings_appearance",
            icon=":material/palette:",
            type="secondary",
        ):
            st.session_state.account_page = "Appearance"
            st.rerun()

    account_role = st.session_state.get("auth_user", {}).get("role", "user").replace("_", " ").title()
    st.markdown(
        f'<div class="profile-section-card"><div class="profile-section-heading"><span class="profile-section-icon">shield_person</span>Account access</div>'
        f'<div class="profile-section-copy">Role: <strong>{html.escape(account_role)}</strong><br>Account status: Approved<br>Email address is your account identifier.</div>'
        f'<div class="profile-note">Your uploaded documents are stored in your account workspace and are not shared with other users.</div></div>',
        unsafe_allow_html=True,
    )


def save_password_change():
    current_password = st.session_state.get("change_current_password", "")
    new_password = st.session_state.get("change_new_password", "")
    confirm_password = st.session_state.get("change_confirm_password", "")
    if len(new_password) < 12:
        st.session_state.security_notice = ("error", "New password must contain at least 12 characters.")
        return
    if new_password != confirm_password:
        st.session_state.security_notice = ("error", "New password and confirmation do not match.")
        return
    try:
        response = api_request(
            "POST",
            "/auth/change-password",
            json={
                "current_password": current_password,
                "new_password": new_password,
                "confirm_password": confirm_password,
            },
            timeout=5,
        )
        response.raise_for_status()
        st.session_state.security_notice = ("success", "Password changed. Other active sessions were revoked.")
        st.session_state.change_current_password = ""
        st.session_state.change_new_password = ""
        st.session_state.change_confirm_password = ""
    except requests.exceptions.HTTPError as error:
        try:
            detail = error.response.json().get("detail", "Could not change the password.")
        except (AttributeError, ValueError):
            detail = "Could not change the password."
        st.session_state.security_notice = ("error", detail)
    except requests.exceptions.RequestException:
        st.session_state.security_notice = ("error", "The security service is unavailable. Your entries remain in this form.")


def revoke_other_session(session_id):
    try:
        response = api_request("DELETE", f"/auth/sessions/{session_id}", timeout=5)
        response.raise_for_status()
        st.session_state.security_notice = ("success", "The selected session was revoked.")
    except requests.exceptions.RequestException:
        st.session_state.security_notice = ("error", "Could not revoke that session. Try again.")


def show_security():
    render_page_heading(
        "Security",
        "Manage your password and active REE sessions."
    )
    st.markdown('<div class="profile-form-title">Change password</div>', unsafe_allow_html=True)
    left, right = st.columns(2, gap="medium")
    with left:
        st.text_input("Current password *", type="password", key="change_current_password", autocomplete="current-password")
        st.text_input("New password *", type="password", key="change_new_password", max_chars=1024, autocomplete="new-password", help="Use at least 12 characters. Passphrases are supported.")
    with right:
        st.text_input("Confirm new password *", type="password", key="change_confirm_password", max_chars=1024, autocomplete="new-password")
    st.button("Update Password", key="change_password_submit", type="primary", on_click=save_password_change)
    notice = st.session_state.get("security_notice")
    if notice:
        kind, message = notice
        st.markdown(f'<div class="profile-notice profile-notice-{kind}">{html.escape(message)}</div>', unsafe_allow_html=True)

    st.markdown('<div class="profile-form-title">Active sessions</div>', unsafe_allow_html=True)
    try:
        response = api_request("GET", "/auth/sessions", timeout=5)
        response.raise_for_status()
        active_sessions = response.json().get("sessions", [])
        if not active_sessions:
            st.info("There are no active sessions.")
        for item in active_sessions:
            current_label = " · This session" if item.get("current") else ""
            with st.container(border=True):
                st.write(f"**Signed in:** {item.get('created_at', 'Unknown')}{current_label}")
                st.caption(f"Expires: {item.get('expires_at', 'Unknown')} · Last activity: {item.get('last_seen_at', 'Unknown')}")
                if not item.get("current") and st.button("Revoke session", key=f"revoke_session_{item['id']}", type="secondary"):
                    revoke_other_session(item["id"])
                    st.rerun()
    except requests.exceptions.RequestException:
        st.error("Active session details are unavailable right now.")

def show_appearance():
    render_page_heading(
        "Appearance",
        "Choose the light or dark theme for this browser session."
    )

    current = "Dark" if st.session_state.dark_mode else "Light"
    if "profile_appearance_choice" not in st.session_state:
        st.session_state.profile_appearance_choice = current

    with st.container(key="profile_appearance_card"):
        st.markdown(
            '<div class="profile-form-title">Workspace theme</div><div class="profile-form-subtitle">This preference is stored in the current browser session.</div>',
            unsafe_allow_html=True,
        )
        preview_theme = st.session_state.get("profile_appearance_choice", current)
        light_class = "selected" if preview_theme == "Light" else ""
        dark_class = "selected" if preview_theme == "Dark" else ""
        st.markdown(
            f"""
            <div class="theme-preview-grid">
                <div class="theme-preview theme-preview-light {light_class}">
                    <div class="theme-preview-bar"></div><strong>Light</strong>
                    <span>Clear surfaces · corporate blue</span>
                </div>
                <div class="theme-preview theme-preview-dark {dark_class}">
                    <div class="theme-preview-bar"></div><strong>Dark</strong>
                    <span>Navy surfaces · soft contrast</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        selected_theme = st.radio(
            "Select appearance",
            ["Light", "Dark"],
            horizontal=True,
            key="profile_appearance_choice",
        )
        changed = selected_theme != current
        notice = st.session_state.get("profile_appearance_notice")
        if notice:
            kind, message = notice
            st.markdown(
                f'<div class="profile-notice profile-notice-{kind}">{html.escape(message)}</div>',
                unsafe_allow_html=True,
            )

        save_col, cancel_col, _ = st.columns([1.2, 0.9, 5], gap="small")
        with save_col:
            st.button(
                "Save Changes",
                key="apply_account_theme",
                icon=":material/save:",
                type="primary",
                disabled=not changed,
                on_click=apply_appearance_change,
            )
        with cancel_col:
            st.button(
                "Cancel",
                key="cancel_appearance_changes",
                icon=":material/close:",
                type="secondary",
                disabled=not changed,
                on_click=cancel_appearance_change,
            )


def show_activity_history():
    render_page_heading(
        "Activity History",
        "Review real account and security activity stored by REE."
    )

    try:
        activity_response = api_request("GET", "/auth/activity?limit=50", timeout=5)
        activity_response.raise_for_status()
        activity_events = activity_response.json().get("events", [])
    except requests.exceptions.RequestException:
        activity_events = []
        st.error("Account activity is temporarily unavailable.")

    history = st.session_state.chat_history
    question_label = "question" if len(history) == 1 else "questions"
    st.markdown(
        f"""
        <div class="profile-section-card profile-history-summary">
            <div class="profile-section-heading"><span class="profile-section-icon">history</span>Account security activity</div>
            <div class="profile-section-copy"><strong>{len(activity_events)}</strong> recent recorded account events.</div>
            <div class="profile-note">Sign-ins, password changes, account status changes, and administrator changes are recorded.</div>
            <div class="profile-section-heading">Current session questions</div>
            <div class="profile-section-copy"><strong>{len(history)}</strong> assistant {question_label} in this session.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if activity_events:
        for event in activity_events[:20]:
            event_name = str(event.get("event_type", "activity")).replace("_", " ").title()
            with st.container(border=True):
                st.write(f"**{event_name}**")
                st.caption(event.get("created_at", ""))

    if history:
        st.markdown('<div class="profile-form-title">Recent questions</div>', unsafe_allow_html=True)
        for index, item in enumerate(reversed(history[-10:]), start=1):
            question = str(item.get("question", "")).strip()
            answer = str(item.get("answer", "")).strip()
            with st.expander(f"{index}. {question[:110] or 'Question'}"):
                st.markdown("**Answer**")
                st.write(answer or "No answer was returned.")
                sources = item.get("sources", [])
                if sources:
                    st.caption("Sources: " + ", ".join(map(str, sources)))
    else:
        st.markdown(
            '<div class="profile-empty-state">No questions have been asked in this session yet. Your questions will appear here.</div>',
            unsafe_allow_html=True,
        )


def show_help_support():
    render_page_heading(
        "Help & Support",
        "Quick guidance for working with documents in your workspace and REE."
    )

    col1, col2 = st.columns(2, gap="medium")
    with col1:
        st.markdown(
            """
            <div class="profile-section-card">
                <div class="profile-section-heading"><span class="profile-section-icon">menu_book</span>Getting started</div>
                <ol class="profile-help-list">
                    <li>Administrators upload company files and wait for indexing to finish.</li>
                    <li>Ask a question in Knowledge Assistant.</li>
                    <li>Check the cited source documents.</li>
                </ol>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Open Knowledge Assistant", key="help_open_assistant", icon=":material/forum:", type="secondary"):
            st.session_state.main_page = "Knowledge Assistant"
            st.session_state.account_page = None
            st.rerun()

    with col2:
        formats = ", ".join(extension.upper() for extension in SUPPORTED_EXTENSIONS)
        backend = "Online" if check_backend() else "Offline"
        backend_class = "online" if backend == "Online" else "offline"
        st.markdown(
            f"""
            <div class="profile-section-card">
                <div class="profile-section-heading"><span class="profile-section-icon">support_agent</span>Workspace support</div>
                <div class="profile-section-copy">Supported formats: {html.escape(formats)}</div>
                <div class="profile-section-copy">Backend: <span class="profile-status-text profile-status-{backend_class}">{backend}</span></div>
                <div class="profile-note">For local troubleshooting, review the FastAPI and Streamlit terminal output and logs/ree.log.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Open Document Library", key="help_open_library", icon=":material/folder_open:", type="secondary"):
            st.session_state.main_page = "Document Library"
            st.session_state.account_page = None
            st.rerun()

    st.markdown('<div class="section-title">Frequently asked questions</div>', unsafe_allow_html=True)
    with st.expander("How do I get a grounded answer?"):
        st.write("Ask a specific question about an uploaded document. Review the source references shown below the answer to confirm the evidence.")
    with st.expander("What happens when the answer is not in my documents?"):
        st.write("The assistant should say that it could not find enough information in the knowledge base. Add or verify the relevant source documents if the answer is expected to be available.")
    with st.expander("Why can an upload fail?"):
        st.write("Check that the file uses a supported format, is below the configured size limit, is not empty or corrupted, and is not already present as a duplicate.")
    with st.expander("Where are profile and appearance preferences stored?"):
        st.write("Profile fields are saved in the local SQLite workspace. Appearance and chat history currently last for the active browser session.")


def show_sign_out():
    render_page_heading(
        "Sign Out",
        "End your authenticated REE session."
    )
    st.markdown(
        """
        <div class="profile-section-card">
            <div class="profile-section-heading"><span class="profile-section-icon">logout</span>Sign out of REE</div>
            <div class="profile-section-copy">
                Signing out revokes this browser session. You will need to sign in again to open the dashboard.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    logout_html = auth_pages.logout_form(
        API_BASE_URL,
        "dark" if st.session_state.dark_mode else "light",
        settings.AUTH_CSRF_COOKIE,
    )
    components.html(logout_html, height=58, scrolling=False)
    if st.button(
        "Cancel",
        key="cancel_sign_out_page",
        icon=":material/close:",
        type="secondary",
    ):
        st.session_state.account_page = None
        st.rerun()


def render_profile_section(renderer):
    with st.container(key="profile_page"):
        renderer()
        render_footer()


# =========================================================
# SIDEBAR NAVIGATION
# =========================================================

with st.sidebar:

    st.markdown(
        f'<div class="sidebar-brand"><img src="{BRAND_MARK_DATA_URI}" alt="" aria-hidden="true"><span>REE</span></div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="sidebar-section">Main menu</div>',
        unsafe_allow_html=True
    )

    for target, icon in NAV_ITEMS:
        slug = target.lower().replace(" ", "_")
        with st.container(key=f"ree_nav_{slug}"):
            if st.button(
                target,
                icon=icon,
                key=f"ree_nav_button_{slug}",
                use_container_width=True,
                type="tertiary",
            ):
                st.session_state.main_page = target
                st.session_state.account_page = None
                st.rerun()

    page = st.session_state.main_page

    st.markdown('<div class="sidebar-divider"></div>', unsafe_allow_html=True)

    st.markdown(
        '<div class="sidebar-section">Appearance</div>',
        unsafe_allow_html=True
    )

    new_theme = st.toggle(
        "Dark Mode",
        value=st.session_state.dark_mode,
        key="sidebar_dark_mode"
    )

    if new_theme != st.session_state.dark_mode:
        st.session_state.dark_mode = new_theme
        st.rerun()

    st.caption(
        "Midnight Navy · Dark Theme"
        if st.session_state.dark_mode
        else "Corporate Blue · Light Theme"
    )

    st.markdown('<div class="sidebar-divider"></div>', unsafe_allow_html=True)
    st.caption("Local AI workspace")
    st.caption("Version 1.0.0")


# =========================================================
# TOP-RIGHT PROFILE MENU
# =========================================================

with st.container(key="ree_profile_trigger"):
    initials = profile_initials(st.session_state.profile_name)
    account_role = "Administrator" if st.session_state.get("auth_user", {}).get("role") == "administrator" else "Standard user"

    with st.popover(initials, help="Open profile menu"):
        st.markdown(
            f"""
            <div class="ree-profile-header">
                <div class="profile-avatar">{html.escape(initials)}</div>
                <div>
                    <div class="profile-name">{html.escape(st.session_state.profile_name)}</div>
                    <div class="profile-role">{html.escape(account_role)}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

        menu_items = [
            (":material/person:", "My Profile"),
            (":material/settings:", "Account Settings"),
            (":material/shield:", "Security"),
            (":material/palette:", "Appearance"),
            (":material/history:", "Activity History"),
            (":material/help:", "Help & Support"),
        ]

        for icon, target in menu_items:
            material_icon = icon.removeprefix(":material/").removesuffix(":")
            profile_href = f"?profile_section={quote(target)}"
            st.markdown(
                f'<a class="ree-profile-menu-link" href="{profile_href}" target="_self">'
                f'<span class="ree-profile-menu-icon" aria-hidden="true">{html.escape(material_icon)}</span>'
                f'<span>{html.escape(target)}</span></a>',
                unsafe_allow_html=True,
            )

        st.markdown('<div style="border-top:1px solid var(--border);margin:4px 0"></div>', unsafe_allow_html=True)
        st.markdown(
            f'<a class="ree-profile-menu-link ree-profile-menu-signout" href="?profile_section={quote("Sign Out")}" target="_self">'
            '<span class="ree-profile-menu-icon" aria-hidden="true">logout</span>'
            '<span>Sign Out</span></a>',
            unsafe_allow_html=True,
        )


# =========================================================
# ACCOUNT PAGE ROUTING
# =========================================================

if st.session_state.account_page == "Sign Out":
    render_profile_section(show_sign_out)

elif st.session_state.account_page == "My Profile":

    render_profile_section(show_account_profile)

elif st.session_state.account_page == "Account Settings":

    render_profile_section(show_account_settings)

elif st.session_state.account_page == "Security":

    render_profile_section(show_security)

elif st.session_state.account_page == "Appearance":

    render_profile_section(show_appearance)

elif st.session_state.account_page == "Activity History":

    render_profile_section(show_activity_history)

elif st.session_state.account_page == "Help & Support":

    render_profile_section(show_help_support)


# =========================================================
# DASHBOARD
# =========================================================

elif page == "Dashboard":

    render_page_heading(
        "Enterprise Dashboard",
        "Manage your documents and AI workspace."
    )

    document_count, chunk_count = get_workspace_stats()
    backend_status = check_backend()

    dashboard_icons = {
        "documents": (
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M7 3.75h7l4.25 4.3v12.2H7z"/><path d="M14 3.75v4.5h4.25M10 12h5M10 15.5h5"/>'
            '</svg>'
        ),
        "chunks": (
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
            '<rect x="4" y="4" width="6.5" height="6.5" rx="1.2"/>'
            '<rect x="13.5" y="4" width="6.5" height="6.5" rx="1.2"/>'
            '<rect x="4" y="13.5" width="6.5" height="6.5" rx="1.2"/>'
            '<rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.2"/>'
            '</svg>'
        ),
        "backend": (
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
            '<rect x="4" y="4" width="16" height="6.5" rx="1.5"/>'
            '<rect x="4" y="13.5" width="16" height="6.5" rx="1.5"/>'
            '<path d="M7.5 7.25h.01M7.5 16.75h.01M11 7.25h5M11 16.75h5"/>'
            '</svg>'
        ),
    }

    col1, col2, col3 = st.columns(3, gap="small")

    with col1:
        render_dashboard_metric(
            "Total documents",
            document_count,
            "Documents available in your workspace",
            dashboard_icons["documents"],
        )

    with col2:
        render_dashboard_metric(
            "Knowledge chunks",
            chunk_count,
            "Indexed knowledge segments",
            dashboard_icons["chunks"],
        )

    with col3:
        render_dashboard_metric(
            "Backend status",
            "Online" if backend_status else "Offline",
            "FastAPI service connection",
            dashboard_icons["backend"],
            status="online" if backend_status else "offline",
        )

    profile_name = html.escape(st.session_state.profile_name.strip() or "there")

    def open_dashboard_page(target):
        st.session_state.main_page = target
        st.session_state.account_page = None
        st.rerun()

    with st.container(key="dashboard_welcome"):
        is_administrator = st.session_state.get("auth_user", {}).get("role") == "administrator"
        welcome_copy = (
            "Manage the shared knowledge base and ask questions with source references."
            if is_administrator
            else "Upload documents to your private workspace and ask questions with source references."
        )
        st.markdown(
            f"""
            <div class="welcome-heading">Welcome, {profile_name}</div>
            <div class="welcome-description">{html.escape(welcome_copy)}</div>
            """,
            unsafe_allow_html=True
        )

        ask_action, upload_action, _ = st.columns([1.05, 1.45, 5], gap="small")
        with ask_action:
            if st.button(
                "Ask AI",
                icon=":material/auto_awesome:",
                key="dashboard_action_ask_ai",
                type="primary",
                use_container_width=True,
            ):
                open_dashboard_page("Knowledge Assistant")
        with upload_action:
            if st.button(
                "Upload Documents",
                icon=":material/cloud_upload:",
                key="dashboard_action_upload_documents",
                type="secondary",
                use_container_width=True,
            ):
                open_dashboard_page("Upload Documents")

    st.markdown(
        '<div class="section-title">Workspace Modules</div>',
        unsafe_allow_html=True
    )

    modules = [
        (
            "Knowledge Assistant",
            "Ask questions about indexed documents and review source references.",
            ":material/forum:",
            "Knowledge Assistant",
            "knowledge_assistant",
        ),
        (
            "Document Management",
            "Browse, preview, and download documents in your workspace.",
            ":material/folder_open:",
            "Document Library",
            "document_management",
        ),
        (
            "Knowledge Analytics",
            "Review document counts, indexed knowledge, and file format distribution.",
            ":material/analytics:",
            "Analytics",
            "knowledge_analytics",
        ),
        (
            "Local AI Infrastructure",
            "View the local AI, embedding, vector index, and backend configuration.",
            ":material/memory:",
            "Settings",
            "local_ai_infrastructure",
        ),
    ]

    module_columns = st.columns(2, gap="small")
    for index, (title, description, icon, target, slug) in enumerate(modules):
        with module_columns[index % 2]:
            with st.container(key=f"dashboard_module_{slug}"):
                if st.button(
                    f"**{title}**\n\n{description}",
                    icon=icon,
                    key=f"dashboard_module_button_{slug}",
                    type="tertiary",
                    use_container_width=True,
                ):
                    open_dashboard_page(target)

    st.write("")

    if backend_status:
        st.success(
            "Backend ready: FastAPI, Ollama model, FAISS index and SQLite."
        )
        readiness = st.session_state.get("backend_readiness", {})
        model_status = readiness.get("checks", {}).get("model", {})
        st.caption(
            "Local model is loaded in memory."
            if model_status.get("loaded")
            else "Local model is installed and will load on demand."
        )
        with st.expander("Service readiness details"):
            render_readiness_details()
    else:
        checks = st.session_state.get("backend_readiness", {}).get("checks", {})
        labels = {
            "fastapi": "FastAPI",
            "ollama": "Ollama",
            "model": "AI model",
            "embedding": "Embedding model",
            "faiss": "FAISS index",
            "sqlite": "SQLite",
        }
        unavailable = [
            labels[name]
            for name, result in checks.items()
            if not result.get("ready", False) and name in labels
        ]
        detail = ", ".join(unavailable) or "FastAPI readiness check"
        st.error(f"Backend needs attention: {detail} is unavailable or not ready.")
        with st.expander("Service readiness details", expanded=True):
            render_readiness_details()

    st.markdown(
        '<div class="section-title">Recent Documents</div>',
        unsafe_allow_html=True
    )

    recent_documents = get_documents()[:5]

    if recent_documents:

        for document in recent_documents:
            render_document(document)

    else:
        st.info("No documents are available yet.")

    render_footer()


# =========================================================
# KNOWLEDGE ASSISTANT
# =========================================================

elif page == "Knowledge Assistant":

    render_page_heading(
        "Knowledge Assistant",
        "Ask questions and retrieve information from documents in your workspace."
    )

    st.markdown(
        """
        <div class="assistant-banner">
            <div class="assistant-banner-title">
                REE Intelligence Assistant
            </div>
            <div class="assistant-banner-description">
                Ask questions about your private knowledge base.
                Answers are generated using your indexed documents
                and include source references when available.
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    toolbar_new, toolbar_clear, _ = st.columns([1, 1.25, 5], gap="small")
    with toolbar_new:
        if st.button("New Chat", key="new_chat", icon=":material/add_comment:"):
            st.session_state.chat_history = []
            st.session_state.pending_question = None
            st.rerun()
    with toolbar_clear:
        if st.button(
            "Clear Conversation", key="clear_chat", icon=":material/delete_sweep:",
            disabled=not st.session_state.chat_history,
        ):
            st.session_state.chat_history = []
            st.session_state.pending_question = None
            st.rerun()

    for chat_index, chat in enumerate(st.session_state.chat_history):

        with st.chat_message("user"):
            st.write(chat["question"])

        with st.chat_message("assistant"):

            st.write(chat["answer"])

            if chat.get("sources"):

                st.caption("Source documents")

                for source in chat["sources"]:
                    st.write(f"📄 {source}")

            if chat_index == len(st.session_state.chat_history) - 1:
                with st.expander("Copy answer"):
                    st.code(chat.get("answer", ""), language=None)
                if st.button(
                    "Regenerate answer", key="regenerate_latest_answer",
                    icon=":material/refresh:",
                ):
                    st.session_state.chat_history.pop()
                    st.session_state.pending_question = chat["question"]
                    st.rerun()

    if not st.session_state.chat_history:

        st.markdown(
            '<div class="section-title">Suggested Questions</div>',
            unsafe_allow_html=True
        )

        suggestions = [
            "What key information appears in the uploaded documents?",
            "What sources support the answer to my question?",
            "Summarize the uploaded document."
        ]

        suggestion_columns = st.columns(len(suggestions), gap="small")
        for index, suggestion in enumerate(suggestions):
            with suggestion_columns[index]:
                if st.button(
                    suggestion, key=f"suggest_{index}",
                    use_container_width=True, type="secondary",
                ):
                    st.session_state.pending_question = suggestion
                    st.rerun()

    question = st.chat_input(
        "Ask a question about your documents..."
    )

    if st.session_state.pending_question:

        question = st.session_state.pending_question
        st.session_state.pending_question = None

    if question and question.strip():
        question = question.strip()

        with st.chat_message("user"):
            st.write(question)

        response_status = None
        try:

            with st.chat_message("assistant"):
                response_status = st.status(
                    "Searching documents and generating a grounded answer...",
                    expanded=True,
                )
                response_status.write(
                    "The local model is checking retrieved document evidence."
                )
                response = api_request(
                    "POST",
                    "/ask",
                    json={"question": question},
                    timeout=max(
                        settings.OLLAMA_TIMEOUT_SECONDS + 5,
                        settings.RAG_SUMMARY_REQUEST_TIMEOUT_SECONDS,
                    ),
                )
                response.raise_for_status()
                result = response.json()
                response_status.update(
                    label="Answer ready; source references checked.",
                    state="complete",
                    expanded=False,
                )

                answer = result.get(
                    "answer",
                    "No answer returned."
                )

                sources = result.get("sources", [])

                if not result.get("success"):
                    st.warning(answer)

                else:

                    st.write(answer)

                    if sources:

                        st.caption("Source documents")

                        for source in sources:
                            st.write(f"📄 {source}")

                st.session_state.chat_history.append({
                    "question": question,
                    "answer": answer,
                    "sources": sources
                })

        except requests.exceptions.ConnectionError:

            if response_status:
                response_status.update(
                    label="Could not reach the REE backend.",
                    state="error",
                    expanded=True,
                )

            st.error(
                "Cannot connect to REE backend. "
                "Please start the FastAPI server."
            )

        except requests.exceptions.Timeout:

            if response_status:
                response_status.update(
                    label="AI request timed out.",
                    state="error",
                    expanded=True,
                )

            st.error(
                "The AI response is taking too long. Please try again."
            )

        except requests.exceptions.HTTPError as error:
            if response_status:
                response_status.update(
                    label="AI request failed.",
                    state="error",
                    expanded=True,
                )
            detail = ""
            try:
                detail = error.response.json().get("detail", "")
            except (AttributeError, ValueError):
                pass
            st.error(detail or f"Backend request failed: {error}")

        except requests.exceptions.RequestException as error:

            if response_status:
                response_status.update(
                    label="AI request failed.",
                    state="error",
                    expanded=True,
                )

            st.error(f"Request failed: {error}")

        except Exception as error:

            if response_status:
                response_status.update(
                    label="AI response could not be completed.",
                    state="error",
                    expanded=True,
                )

            st.error(f"Unexpected error: {error}")

    render_footer()


# =========================================================
# DOCUMENT LIBRARY
# =========================================================

elif page == "Document Library":

    render_page_heading(
        "Document Library",
        "Browse and search documents stored in your workspace."
    )

    document_folder = active_document_folder()
    documents = get_documents()
    metadata = [get_document_metadata(name) for name in documents]

    search_col, type_col, sort_col = st.columns([2.2, 1, 1.2], gap="small")
    with search_col:
        search_text = st.text_input(
            "Search documents", placeholder="Search by filename...", key="library_search"
        ).strip().casefold()
    with type_col:
        available_types = sorted({item["type"] for item in metadata})
        selected_type = st.selectbox("File type", ["All types", *available_types])
    with sort_col:
        sort_by = st.selectbox(
            "Sort by", ["Name (A to Z)", "Name (Z to A)", "Recently modified", "Largest first"]
        )

    filtered = [
        item for item in metadata
        if search_text in item["name"].casefold()
        and (selected_type == "All types" or item["type"] == selected_type)
    ]
    if sort_by == "Name (Z to A)":
        filtered.sort(key=lambda item: item["name"].casefold(), reverse=True)
    elif sort_by == "Recently modified":
        filtered.sort(key=lambda item: os.path.getmtime(os.path.join(document_folder, item["name"])), reverse=True)
    elif sort_by == "Largest first":
        filtered.sort(key=lambda item: os.path.getsize(os.path.join(document_folder, item["name"])), reverse=True)
    else:
        filtered.sort(key=lambda item: item["name"].casefold())

    metric_total, metric_matches = st.columns(2, gap="small")
    with metric_total:
        render_metric("Total documents", len(documents), "Files stored")
    with metric_matches:
        render_metric("Matching documents", len(filtered), "Current results")

    if filtered:
        st.markdown('<div class="section-title">Documents</div>', unsafe_allow_html=True)
        st.dataframe(
            [{"Document": item["name"], "Type": item["type"], "Size": item["size"], "Modified": item["modified"]} for item in filtered],
            hide_index=True,
            use_container_width=True,
            column_config={"Document": st.column_config.TextColumn("Document", width="large")},
        )

        selected_document = st.selectbox(
            "Preview or download", [item["name"] for item in filtered], key="library_selected_document"
        )
        path = os.path.join(document_folder, selected_document)
        is_administrator = st.session_state.get("auth_user", {}).get("role") == "administrator"
        if is_administrator:
            detail_col, download_col, delete_col = st.columns([3.8, 1.2, 1.2], gap="small")
        else:
            detail_col, download_col = st.columns([4, 1.3], gap="small")
        with detail_col:
            st.caption(
                f"{os.path.splitext(selected_document)[1].lstrip('.').upper()} · "
                f"{get_document_metadata(selected_document, document_folder)['size']} · stored in your workspace"
            )
        with download_col:
            with open(path, "rb") as file_handle:
                st.download_button(
                    "Download", file_handle, file_name=selected_document,
                    key="library_download_document", icon=":material/download:",
                    use_container_width=True,
                )
        if is_administrator:
            with delete_col:
                if st.button(
                    "Delete",
                    key="library_delete_document",
                    icon=":material/delete:",
                    type="secondary",
                    use_container_width=True,
                    disabled=len(documents) <= 1,
                    help="The final indexed document must remain until empty-index support is added.",
                ):
                    confirm_delete_document(selected_document)

        if os.path.splitext(selected_document)[1].lower() in {".txt", ".md", ".json", ".csv", ".html", ".htm"}:
            with st.expander("Text preview"):
                try:
                    with open(path, "r", encoding="utf-8", errors="replace") as file_handle:
                        preview = file_handle.read(20_000)
                    st.code(preview, language=None, wrap_lines=True)
                    if os.path.getsize(path) > 20_000:
                        st.caption("Preview is limited to the first 20,000 characters. Download the file to view the full document.")
                except OSError:
                    st.error("This document could not be previewed.")
    elif documents:
        st.info("No documents match the current search and file type filters.")
    else:
        st.info("No documents are available yet. Upload a document to begin building the knowledge base.")

    render_footer()


# =========================================================
# UPLOAD DOCUMENTS
# =========================================================

elif page == "Upload Documents":

    is_administrator = st.session_state.get("auth_user", {}).get("role") == "administrator"
    render_page_heading(
        "Upload Documents",
        "Add documents to the shared knowledge base." if is_administrator else "Add documents to your private knowledge base."
    )

    st.markdown(
        """
        <div class="welcome-panel">
            <div class="welcome-heading">Build Your Knowledge Base</div>
            <div class="welcome-description">
                Upload supported documents. REE will process the files and update
                the searchable knowledge index for your workspace.
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.caption(
        f"Accepted by the backend: {', '.join(ext.upper() for ext in SUPPORTED_EXTENSIONS)} "
        f"· Maximum size: {settings.MAX_UPLOAD_SIZE_BYTES / (1024 * 1024):g} MB per file"
    )

    uploaded_files = st.file_uploader(
        "Select Documents",
        type=SUPPORTED_EXTENSIONS,
        accept_multiple_files=True,
        help="You can select multiple supported files."
    )

    if uploaded_files:

        st.markdown(
            '<div class="section-title">Selected Documents</div>',
            unsafe_allow_html=True
        )

        oversized_files = []
        for uploaded_file in uploaded_files:
            selected_size = len(uploaded_file.getvalue())
            if selected_size > settings.MAX_UPLOAD_SIZE_BYTES:
                oversized_files.append(uploaded_file.name)
            size_label = (
                f"{selected_size / (1024 * 1024):.2f} MB"
                if selected_size >= 1024 * 1024
                else f"{selected_size / 1024:.1f} KB"
            )
            st.caption(f"{uploaded_file.name} · {size_label}")
        if oversized_files:
            st.error(
                "Files over the configured size limit cannot be uploaded: "
                + ", ".join(oversized_files)
            )


        if st.button(
            "Upload and Index Documents",
            type="primary",
            icon=":material/cloud_upload:",
            disabled=bool(oversized_files),
        ):

            try:

                files_to_upload = []

                for uploaded_file in uploaded_files:

                    mime_type = (
                        mimetypes.guess_type(uploaded_file.name)[0]
                        or "application/octet-stream"
                    )

                    files_to_upload.append((
                        "files",
                        (
                            uploaded_file.name,
                            uploaded_file.getvalue(),
                            mime_type
                        )
                    ))

                with st.status(
                    "Uploading documents and updating the knowledge index...",
                    expanded=True,
                ) as upload_status:
                    upload_status.write(f"Sending {len(files_to_upload)} file(s) to FastAPI.")

                    response = api_request(
                        "POST",
                        "/upload",
                        files=files_to_upload,
                        timeout=600
                    )

                    response.raise_for_status()
                    result = response.json()
                    upload_status.update(
                        label="Upload and indexing complete.", state="complete", expanded=False
                    )

                if result.get("success"):

                    st.success(
                        result.get(
                            "message",
                            "Documents uploaded successfully."
                        )
                    )

                    st.markdown(
                        '<div class="section-title">Upload Summary</div>',
                        unsafe_allow_html=True
                    )

                    for filename in result.get(
                        "uploaded_documents", []
                    ):
                        st.write(f"📄 {filename}")

                    col1, col2 = st.columns(2)

                    with col1:
                        st.metric(
                            "Knowledge Chunks",
                            result.get("total_chunks", 0)
                        )

                    with col2:
                        st.metric(
                            "FAISS Vectors",
                            result.get("total_vectors", 0)
                        )

                    st.info(
                        "Your documents have been added to the REE knowledge index."
                    )

                else:

                    st.error(
                        result.get(
                            "message",
                            "Document upload was unsuccessful."
                        )
                    )

            except requests.exceptions.ConnectionError:

                st.error(
                    "Cannot connect to REE backend. "
                    "Please start the FastAPI server."
                )

            except requests.exceptions.Timeout:

                st.error(
                    "Document indexing took too long. "
                    "Please check the backend terminal."
                )

            except requests.exceptions.HTTPError as error:

                try:
                    detail = response.json().get(
                        "detail",
                        str(error)
                    )

                except (ValueError, AttributeError):
                    detail = str(error)

                st.error(f"Upload failed: {detail}")

            except requests.exceptions.RequestException as error:

                st.error(f"Upload request failed: {error}")

            except Exception as error:

                st.error(f"Unexpected error: {error}")

    render_footer()


# =========================================================
# ANALYTICS
# =========================================================

elif page == "Analytics":

    render_page_heading(
        "Knowledge Analytics",
        "Understand your document collection and knowledge index."
    )

    documents, chunks = get_workspace_stats()
    backend_status = check_backend()
    readiness_checks = st.session_state.get("backend_readiness", {}).get("checks", {})
    faiss_status = readiness_checks.get("faiss", {})
    if st.session_state.get("auth_user", {}).get("role") == "user":
        faiss_status = {
            "ready": True,
            "vectors": chunks,
        }

    col1, col2, col3, col4 = st.columns(4, gap="small")

    with col1:

        render_metric(
            "Total documents",
            documents,
            "Files in the workspace"
        )

    with col2:

        render_metric(
            "Indexed chunks",
            chunks,
            "Knowledge segments"
        )

    with col3:
        render_metric(
            "FAISS vectors",
            faiss_status.get("vectors", 0) if faiss_status.get("ready") else "—",
            "Available indexed vectors",
        )

    with col4:
        render_metric(
            "Backend",
            "Online" if backend_status else "Offline",
            "FastAPI connection"
        )

    with st.expander("Backend and AI service readiness"):
        render_readiness_details()

    st.markdown(
        '<div class="section-title">Document Format Distribution</div>',
        unsafe_allow_html=True
    )

    document_list = get_documents()
    format_counts = {}

    for document in document_list:

        extension = os.path.splitext(document)[1].upper()

        if extension:
            format_counts[extension] = (
                format_counts.get(extension, 0) + 1
            )

    if format_counts:

        st.bar_chart(
            format_counts,
            horizontal=True
        )

        total_formats = sum(format_counts.values()) or 1
        st.caption(
            "Format share: "
            + " · ".join(
                f"{extension} {count / total_formats:.0%}"
                for extension, count in sorted(format_counts.items())
            )
        )

        st.markdown(
            '<div class="section-title">Format Summary</div>',
            unsafe_allow_html=True
        )

        for extension, count in sorted(format_counts.items()):
            st.write(f"**{extension}** — {count} document(s)")

    else:
        st.info(
            "Upload documents to view format distribution analytics."
        )

    render_footer()


# =========================================================
# SETTINGS
# =========================================================

elif page == "Settings":

    render_page_heading(
        "Settings",
        "Application information, AI configuration and system status."
    )

    st.markdown(
        '<div class="section-title">Application Information</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        f"""
        <div class="info-card">
            <div class="info-card-heading">
                REE
            </div>
            <div class="info-card-description">
                Version: 1.0.0<br>
                Environment: {html.escape(settings.ENVIRONMENT.title())}<br>
                Application Type: Enterprise AI Workspace
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.write("")

    st.markdown(
        '<div class="section-title">AI Configuration</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        f"""
        <div class="info-card">
            <div class="info-card-heading">AI Infrastructure</div>
            <div class="info-card-description">
                AI Provider: Ollama<br>
                Language Model: {html.escape(settings.OLLAMA_MODEL)}<br>
                Embedding Model: {html.escape(settings.EMBEDDING_MODEL)}<br>
                Vector Database: FAISS<br>
                Backend Framework: FastAPI<br>
                Frontend Framework: Streamlit
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.write("")

    st.markdown(
        '<div class="section-title">Appearance</div>',
        unsafe_allow_html=True
    )

    st.info(
        "Current appearance: Dark Mode"
        if st.session_state.dark_mode
        else "Current appearance: Light Mode"
    )

    st.caption(
        "Use the Dark Mode switch in the sidebar "
        "or the profile menu to change the appearance."
    )

    st.write("")

    st.markdown(
        '<div class="section-title">Backend Connection</div>',
        unsafe_allow_html=True
    )

    if st.button("Refresh service status", key="settings_refresh_status", icon=":material/refresh:"):
        st.session_state.backend_readiness = {}

    if check_backend():
        st.success("Backend connection is active.")
    else:
        st.error("Backend is currently offline.")

    render_readiness_details()

    st.write("")

    st.markdown(
        '<div class="section-title">Supported File Formats</div>',
        unsafe_allow_html=True
    )

    st.write(
        ", ".join(
            extension.upper()
            for extension in SUPPORTED_EXTENSIONS
        )
    )

    if st.session_state.get("auth_user", {}).get("role") == "administrator":
        st.markdown('<div class="section-title">Account Management and Roles</div>', unsafe_allow_html=True)
        st.caption("New registrations are active standard users with private document workspaces. Existing legacy pending accounts can still be reviewed here.")

        def load_admin_users(status):
            response = api_request("GET", f"/auth/admin/users?status={status}", timeout=5)
            response.raise_for_status()
            return response.json().get("users", [])

        def apply_admin_user_action(method, endpoint, payload=None):
            try:
                response = api_request(method, endpoint, json=payload, timeout=5)
                response.raise_for_status()
                st.session_state.admin_account_notice = ("success", "Account access was updated.")
            except requests.exceptions.HTTPError as error:
                try:
                    message = error.response.json().get("detail", "Could not update account access.")
                except (AttributeError, ValueError):
                    message = "Could not update account access."
                st.session_state.admin_account_notice = ("error", str(message))
            except requests.exceptions.RequestException:
                st.session_state.admin_account_notice = ("error", "The account service is unavailable.")

        account_notice = st.session_state.get("admin_account_notice")
        if account_notice:
            notice_kind, notice_message = account_notice
            st.markdown(
                f'<div class="profile-notice profile-notice-{notice_kind}">{html.escape(notice_message)}</div>',
                unsafe_allow_html=True,
            )

        try:
            pending_accounts = load_admin_users("pending")
            if pending_accounts:
                for account in pending_accounts:
                    with st.container(border=True):
                        info_col, action_col = st.columns([4, 1.4], gap="small")
                        with info_col:
                            st.write(f"**{account['full_name']}** · {account['email']}")
                            st.caption(f"{account.get('department') or 'No department'} · Requested {account['created_at']}")
                        with action_col:
                            if st.button("Approve", key=f"approve_account_{account['id']}", type="primary"):
                                apply_admin_user_action("POST", f"/auth/admin/users/{account['id']}/approve", {})
                                st.rerun()
                            if st.button("Decline", key=f"decline_account_{account['id']}", type="secondary"):
                                apply_admin_user_action("POST", f"/auth/admin/users/{account['id']}/suspend", {})
                                st.rerun()
            else:
                st.info("There are no accounts waiting for approval.")

            active_accounts = load_admin_users("active")
            with st.expander(f"Active accounts ({len(active_accounts)})"):
                for account in active_accounts:
                    with st.container(border=True):
                        name_col, role_col, actions_col = st.columns([2.8, 1.5, 1.5], gap="small")
                        with name_col:
                            st.write(f"**{account['full_name']}**")
                            st.caption(account["email"])
                        with role_col:
                            role_label = "Administrator" if account["role"] == "administrator" else "Standard user"
                            selected_role = st.selectbox(
                                "Role",
                                ["Standard user", "Administrator"],
                                index=1 if account["role"] == "administrator" else 0,
                                key=f"role_select_{account['id']}",
                                disabled=account["id"] == st.session_state.auth_user.get("id"),
                                label_visibility="collapsed",
                            )
                        with actions_col:
                            if selected_role != role_label and st.button("Save role", key=f"save_role_{account['id']}", type="secondary"):
                                role_value = "administrator" if selected_role == "Administrator" else "user"
                                apply_admin_user_action("POST", f"/auth/admin/users/{account['id']}/role", {"role": role_value})
                                st.rerun()
                            if account["id"] != st.session_state.auth_user.get("id") and st.button("Suspend", key=f"suspend_account_{account['id']}", type="secondary"):
                                apply_admin_user_action("POST", f"/auth/admin/users/{account['id']}/suspend", {})
                                st.rerun()
        except requests.exceptions.HTTPError as error:
            st.error(f"Account administration failed: {error}")
        except requests.exceptions.RequestException:
            st.error("Account administration is temporarily unavailable.")

    render_footer()
