"""Accessible, responsive HTML pages used before Streamlit authentication."""

from __future__ import annotations

import base64
import html
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BRAND_MARK_PATH = ROOT / "assets" / "ree_favicon.png"
BRAND_MARK_DATA_URI = "data:image/png;base64," + base64.b64encode(BRAND_MARK_PATH.read_bytes()).decode("ascii")
EYE_OPEN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 12s3.4-6 9.5-6 9.5 6 9.5 6-3.4 6-9.5 6-9.5-6-9.5-6Z"/><circle cx="12" cy="12" r="2.5"/></svg>'
EYE_CLOSED = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m3 3 18 18M10.6 6.2A9.8 9.8 0 0 1 12 6c6.1 0 9.5 6 9.5 6a15.6 15.6 0 0 1-3 3.6M6.2 6.2C3.8 7.7 2.5 12 2.5 12s3.4 6 9.5 6c1.4 0 2.6-.3 3.7-.9"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>'

ERRORS = {
    "invalid_credentials": "Email address or password is incorrect.",
    "account_activation_required": "This existing account needs one-time activation. Contact the REE administrator.",
    "account_unavailable": "This account is not currently active. Contact your REE administrator.",
    "login_rate_limited": "Too many failed sign-in attempts. Wait a few minutes and try again.",
    "invalid_name": "Enter a name containing 2 to 50 characters.",
    "invalid_email": "Enter a valid email address.",
    "weak_password": "Use a password with at least 12 characters.",
    "password_mismatch": "Passwords do not match. Check both password fields.",
    "policies_required": "Accept both policies to create an account.",
    "duplicate_email": "An account with that email address already exists. Sign in or use another email.",
    "invalid_department": "Department must be 120 characters or fewer.",
    "smtp_unavailable": "Password reset email delivery is not configured. Contact your REE administrator.",
    "smtp_delivery_failed": "The reset email could not be delivered. Check SMTP configuration or contact your administrator.",
    "reset_token_invalid": "This reset link is invalid or expired. Request a new link.",
    "origin_rejected": "The authentication request was rejected. Reload REE and try again.",
    "backend_unavailable": "The authentication service is unavailable. Start FastAPI and try again.",
}

NOTICES = {
    "registration_complete": "Your account is ready. Sign in with your registered email and password.",
    "reset_sent": "If an active account matches that address, a reset email has been sent.",
    "password_reset": "Password updated. Sign in using your new password.",
    "signed_out": "You have signed out.",
    "welcome": "You are signed in.",
}


STYLE = r"""
* { box-sizing: border-box; }
:root { color-scheme: light; --page:#F3F6FB; --surface:#FFFFFF; --text:#13233B; --muted:#5D6B7F; --line:#DCE4EF; --blue:#315EDB; --blue-hover:#244CBC; --soft:#EAF0FF; --error:#B42318; --error-bg:#FFF1F0; --success:#067647; --success-bg:#ECFDF3; }
:root[data-theme="dark"] { color-scheme:dark; --page:#0D1728; --surface:#152238; --text:#F1F5FB; --muted:#B4C0D0; --line:#304158; --blue:#7796FF; --blue-hover:#91A8FF; --soft:#202F4C; --error:#FDA29B; --error-bg:#3B2227; --success:#6CE9A6; --success-bg:#12362B; }
html,body { margin:0; min-height:100%; background:var(--page); color:var(--text); font-family:Inter,"Segoe UI",Arial,sans-serif; font-size:14px; line-height:1.5; }
body { min-height:100vh; }
.auth-page { min-height:100vh; padding:24px clamp(18px,4vw,64px) 38px; background:var(--page); }
.auth-topbar { max-width:1180px; margin:0 auto 22px; min-height:42px; display:flex; align-items:center; justify-content:space-between; }
.brand { display:inline-flex; align-items:center; gap:9px; color:var(--text); font-family:Sora,Inter,"Segoe UI",Arial,sans-serif; font-size:24px; line-height:1; font-weight:700; letter-spacing:-.03em; text-decoration:none; }
.brand::before { content:""; display:block; flex:none; width:28px; height:28px; background:url("__REE_BRAND_MARK__") center/contain no-repeat; }
.auth-intro .brand::before { display:none; }
.theme-button { border:1px solid var(--line); background:var(--surface); color:var(--text); border-radius:9px; height:38px; padding:0 12px; font-family:Inter,"Segoe UI",sans-serif; font-size:13px; font-weight:600; cursor:pointer; }
.shell { width:min(100%,1180px); margin:0 auto; }
.landing { min-height:calc(100vh - 112px); display:grid; grid-template-columns:minmax(0,1.15fr) minmax(320px,.85fr); align-items:center; gap:clamp(30px,7vw,100px); padding:20px 0 70px; }
.landing h1 { max-width:680px; margin:0 0 18px; font-size:clamp(38px,5.3vw,64px); line-height:1.08; letter-spacing:-.045em; }
.landing-copy { max-width:570px; margin:0; color:var(--muted); font-size:18px; line-height:1.65; }
.landing-note { margin-top:34px; padding-top:22px; border-top:1px solid var(--line); color:var(--muted); max-width:520px; }
.landing-card { padding:30px; background:var(--surface); border:1px solid var(--line); border-radius:18px; box-shadow:0 16px 40px rgba(17,35,61,.08); }
.landing-card h2 { margin:0 0 9px; font-size:21px; }
.landing-card p { color:var(--muted); margin:0 0 20px; }
.button,.button-secondary { display:inline-flex; justify-content:center; align-items:center; min-height:44px; border-radius:9px; border:1px solid transparent; padding:0 17px; color:#fff; background:var(--blue); font:600 14px Inter,"Segoe UI",sans-serif; text-decoration:none; cursor:pointer; transition:background .15s ease,transform .15s ease; }
.button:hover { background:var(--blue-hover); color:#fff; transform:translateY(-1px); }
.button-secondary { color:var(--text); background:var(--surface); border-color:var(--line); }
.button-secondary:hover { border-color:var(--blue); color:var(--blue); }
.wide { width:100%; }
.auth-layout { width:min(100%,1000px); min-height:min(720px,calc(100vh - 125px)); display:grid; grid-template-columns:1fr 1fr; margin:0 auto; background:var(--surface); border:1px solid var(--line); border-radius:16px; overflow:hidden; box-shadow:0 18px 46px rgba(17,35,61,.09); }
.auth-intro { padding:clamp(28px,5vw,66px); background:linear-gradient(145deg,var(--soft),var(--surface)); display:flex; flex-direction:column; justify-content:center; }
.auth-intro .brand { margin-bottom:54px; }
.auth-intro h1 { margin:0 0 15px; font-size:clamp(29px,4vw,42px); line-height:1.15; letter-spacing:-.035em; }
.auth-intro p { max-width:400px; margin:0; color:var(--muted); font-size:15px; line-height:1.65; }
.form-panel { width:100%; max-width:440px; margin:auto; padding:clamp(24px,5vw,60px); }
.form-panel h1 { margin:0 0 6px; font-size:27px; line-height:1.2; letter-spacing:-.025em; }
.form-lead { margin:0 0 23px; color:var(--muted); }
.auth-form { display:grid; gap:14px; }
.field { min-width:0; }
.field label { display:block; margin:0 0 6px; color:var(--text); font-size:13px; font-weight:600; }
.field input { display:block; width:100%; height:43px; border:1px solid var(--line); border-radius:8px; background:var(--surface); color:var(--text); padding:0 12px; font:14px Inter,"Segoe UI",sans-serif; outline:none; }
.field input:focus { border-color:var(--blue); box-shadow:0 0 0 3px color-mix(in srgb,var(--blue) 18%,transparent); }
.field input::placeholder { color:var(--muted); opacity:.8; }
.field-error { min-height:0; margin:5px 0 0; color:var(--error); font-size:12px; }
.password-wrap { position:relative; }
.password-wrap input { padding-right:52px; }
.show-password { position:absolute; right:5px; top:4px; width:38px; height:35px; display:grid; place-items:center; border:0; border-radius:6px; background:transparent; color:var(--muted); cursor:pointer; }
.show-password:hover { color:var(--blue); background:var(--soft); }
.show-password svg { width:19px; height:19px; }
.form-row { display:flex; align-items:center; justify-content:space-between; gap:12px; }
.check { display:inline-flex; align-items:flex-start; gap:8px; color:var(--muted); font-size:12px; cursor:pointer; }
.check input { accent-color:var(--blue); margin:3px 0 0; }
.text-link { color:var(--blue); text-decoration:none; font-weight:600; }
.text-link:hover { text-decoration:underline; }
.form-foot { margin:18px 0 0; color:var(--muted); text-align:center; font-size:13px; }
.back-link { display:inline-block; margin-top:17px; color:var(--muted); font-size:13px; text-decoration:none; }
.notice { margin:0 0 17px; border-radius:8px; padding:10px 12px; font-size:13px; }
.notice.error { color:var(--error); background:var(--error-bg); border:1px solid color-mix(in srgb,var(--error) 22%,transparent); }
.notice.success { color:var(--success); background:var(--success-bg); border:1px solid color-mix(in srgb,var(--success) 20%,transparent); }
.notice.info { color:var(--text); background:var(--soft); border:1px solid var(--line); }
.policy-checks { display:grid; gap:9px; margin:1px 0 3px; }
.policy-copy { margin:-4px 0 2px; padding:0 10px 0 25px; color:var(--muted); font-size:11px; }
.policy-page { max-width:820px; margin:0 auto; padding:26px clamp(20px,5vw,52px); background:var(--surface); border:1px solid var(--line); border-radius:14px; }
.policy-page h1 { margin:0 0 10px; font-size:30px; }
.policy-page h2 { margin:24px 0 7px; font-size:19px; }
.policy-page p,.policy-page li { color:var(--muted); }
.policy-page ul { padding-left:21px; }
.policy-page a { color:var(--blue); }
.landing-page { padding:0; }
.landing-page .auth-topbar { max-width:none; min-height:72px; margin:0; padding:0 clamp(18px,5vw,76px); border-bottom:1px solid var(--line); background:var(--surface); gap:20px; }
.landing-nav { display:flex; align-items:center; gap:clamp(14px,2.2vw,32px); margin-left:auto; }
.landing-nav a { color:var(--muted); font-size:14px; text-decoration:none; white-space:nowrap; transition:color .16s ease; }
.landing-nav a:hover { color:var(--blue); }
.landing-nav a:focus-visible,.landing-actions a:focus-visible,.landing-footer a:focus-visible,.landing-faq summary:focus-visible,.theme-button:focus-visible { outline:3px solid color-mix(in srgb,var(--blue) 55%,transparent); outline-offset:3px; }
.landing-nav .nav-login { color:var(--text); }
.landing-nav .nav-cta { display:inline-flex; align-items:center; justify-content:center; min-height:40px; padding:0 17px; border-radius:10px; background:var(--blue); color:#fff; font-weight:650; }
.landing-nav .nav-cta:hover { color:#fff; background:var(--blue-hover); }
.landing-page .theme-button { flex:none; }
.landing-site { width:100%; overflow:hidden; }
.landing-container { width:min(100%,1180px); margin:0 auto; padding-left:clamp(20px,5vw,72px); padding-right:clamp(20px,5vw,72px); }
.landing-hero { position:relative; isolation:isolate; padding:clamp(52px,8vw,104px) 0 clamp(54px,7vw,88px); background:linear-gradient(132deg,color-mix(in srgb,var(--blue) 11%,var(--page)),var(--page) 67%); }
.landing-hero::before { position:absolute; z-index:-1; content:""; width:420px; height:420px; border-radius:50%; right:-180px; top:-210px; background:radial-gradient(circle,color-mix(in srgb,var(--blue) 13%,transparent),transparent 68%); }
.landing-hero-grid { display:grid; grid-template-columns:minmax(0,1.04fr) minmax(340px,.96fr); align-items:center; gap:clamp(32px,6vw,82px); }
.landing-eyebrow { display:inline-flex; align-items:center; gap:8px; padding:7px 12px; margin:0 0 21px; border-radius:999px; color:var(--success); background:var(--success-bg); font-size:13px; font-weight:650; }
.landing-eyebrow::before { content:""; width:7px; height:7px; border-radius:50%; background:var(--success); }
.landing-hero h1 { max-width:700px; margin:0 0 19px; font-size:clamp(38px,5.3vw,62px); line-height:1.08; letter-spacing:-.045em; }
.landing-hero-copy { max-width:590px; margin:0; color:var(--muted); font-size:clamp(16px,1.6vw,19px); line-height:1.65; }
.landing-actions { display:flex; flex-wrap:wrap; gap:12px; margin-top:28px; }
.landing-actions .button,.landing-actions .button-secondary { min-height:48px; border-radius:11px; }
.landing-preview { min-width:0; padding:21px; border:1px solid var(--line); border-radius:20px; background:var(--surface); box-shadow:0 20px 52px rgba(24,53,104,.13); animation:landing-rise .55s ease both; }
.landing-preview-head { display:flex; align-items:center; justify-content:space-between; gap:12px; margin-bottom:16px; }
.landing-preview-brand { display:flex; align-items:center; gap:9px; font-weight:700; }
.landing-spark { display:grid; place-items:center; width:31px; height:31px; border-radius:9px; color:var(--blue); background:var(--soft); }
.landing-spark svg,.landing-step-icon svg,.landing-feature-icon svg { width:19px; height:19px; }
.landing-preview-label { color:var(--muted); font-size:12px; }
.landing-question { margin:0 0 14px; padding:14px 15px; border-radius:11px; background:var(--soft); font-size:14px; }
.landing-answer { display:flex; align-items:flex-start; gap:10px; margin:0; color:var(--text); font-size:14px; line-height:1.55; }
.landing-answer-mark { flex:none; color:var(--success); font-size:18px; line-height:1.1; }
.landing-source-note { margin:13px 0 0 27px; padding:10px 12px; border-radius:9px; color:var(--muted); background:color-mix(in srgb,var(--success) 9%,var(--surface)); font-size:12px; }
.landing-preview-caption { margin:15px 0 0; color:var(--muted); font-size:11px; }
.landing-wave { display:block; width:100%; height:54px; margin-top:38px; color:color-mix(in srgb,var(--success) 24%,var(--page)); }
.landing-section { padding:clamp(54px,7vw,82px) 0; }
.landing-section-heading { max-width:700px; margin:0 auto 31px; text-align:center; }
.landing-section-heading h2 { margin:0 0 9px; font-size:clamp(25px,3vw,34px); line-height:1.2; letter-spacing:-.025em; }
.landing-section-heading p { margin:0; color:var(--muted); font-size:16px; }
.landing-steps { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:16px; }
.landing-step,.landing-feature { min-width:0; padding:22px; border:1px solid var(--line); border-radius:15px; background:var(--surface); transition:transform .18s ease,border-color .18s ease,box-shadow .18s ease; }
.landing-step:hover,.landing-feature:hover { transform:translateY(-3px); border-color:color-mix(in srgb,var(--blue) 42%,var(--line)); box-shadow:0 12px 28px rgba(24,53,104,.08); }
.landing-step-icon,.landing-feature-icon { display:grid; place-items:center; width:40px; height:40px; margin-bottom:13px; border-radius:11px; color:var(--blue); background:var(--soft); }
.landing-step h3,.landing-feature h3 { margin:0 0 6px; font-size:17px; line-height:1.35; }
.landing-step p,.landing-feature p { margin:0; color:var(--muted); font-size:14px; line-height:1.55; }
.landing-features { padding-top:12px; }
.landing-feature-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:15px; }
.landing-feature { padding:20px; }
.landing-feature-icon { width:36px; height:36px; margin-bottom:11px; }
.landing-faq { background:color-mix(in srgb,var(--blue) 4%,var(--page)); }
.landing-faq-list { width:min(100%,800px); margin:0 auto; display:grid; gap:10px; }
.landing-faq details { padding:16px 18px; border:1px solid var(--line); border-radius:12px; background:var(--surface); }
.landing-faq summary { cursor:pointer; color:var(--text); font-size:15px; font-weight:650; }
.landing-faq details p { margin:10px 0 0; color:var(--muted); line-height:1.6; }
.landing-cta { padding:42px 20px; border-radius:18px; text-align:center; color:#fff; background:linear-gradient(120deg,var(--blue),color-mix(in srgb,var(--blue) 72%,#15294D)); }
.landing-cta h2 { margin:0 0 10px; font-size:clamp(23px,3vw,30px); }
.landing-cta p { margin:0 0 20px; color:rgba(255,255,255,.82); }
.landing-cta .button-secondary { background:#fff; color:#183C9B; border-color:#fff; }
.landing-footer { margin-top:50px; padding:25px 0; border-top:1px solid var(--line); }
.landing-footer-row { display:flex; align-items:center; justify-content:space-between; gap:18px; }
.landing-footer-brand { display:inline-flex; align-items:center; gap:8px; color:var(--text); font-family:Sora,Inter,"Segoe UI",Arial,sans-serif; font-size:19px; font-weight:700; letter-spacing:-.025em; line-height:1; }
.landing-footer-brand::before { content:""; display:block; flex:none; width:24px; height:24px; background:url("__REE_BRAND_MARK__") center/contain no-repeat; }
.landing-footer-links { display:flex; flex-wrap:wrap; gap:18px; }
.landing-footer a { color:var(--muted); font-size:13px; text-decoration:none; }
.landing-footer a:hover { color:var(--blue); }
.landing-footer-note { margin:10px 0 0; color:var(--muted); font-size:12px; }
@keyframes landing-rise { from { opacity:0; transform:translateY(9px); } to { opacity:1; transform:translateY(0); } }
.spinner { display:inline-block; width:15px; height:15px; margin-right:8px; vertical-align:-3px; border:2px solid rgba(255,255,255,.45); border-top-color:white; border-radius:50%; animation:spin .7s linear infinite; }
@keyframes spin { to { transform:rotate(360deg); } }
@media (max-width:900px) { .landing-nav { gap:15px; } .landing-hero-grid { grid-template-columns:minmax(0,1fr) minmax(300px,.9fr); gap:28px; } .landing-feature-grid { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media (max-width:760px) { .auth-page:not(.landing-page) { padding:16px 14px 24px; } .auth-page:not(.landing-page) .auth-topbar { margin-bottom:12px; } .landing-page .auth-topbar { min-height:64px; padding:10px 18px; flex-wrap:wrap; } .landing-nav { order:3; width:100%; justify-content:center; flex-wrap:wrap; margin:0; padding:5px 0 2px; gap:8px clamp(14px,4vw,28px); } .landing-nav a { font-size:13px; } .landing-page .theme-button { margin-left:auto; } .landing-container { padding-left:20px; padding-right:20px; } .landing-hero { padding:48px 0 43px; } .landing-hero-grid { grid-template-columns:1fr; gap:30px; } .landing-hero h1 { max-width:620px; font-size:clamp(38px,8vw,54px); } .landing-preview { max-width:620px; width:100%; margin:0 auto; } .landing-wave { margin-top:27px; } .landing-steps { gap:12px; } .landing-step { padding:17px; } .auth-layout { min-height:auto; grid-template-columns:1fr; } .auth-intro { padding:24px; min-height:210px; } .auth-intro .brand { margin-bottom:30px; } .auth-intro h1 { font-size:28px; } .form-panel { padding:25px 22px 30px; } }
@media (max-width:520px) { .landing-nav { justify-content:center; gap:8px 14px; } .landing-nav a { font-size:12px; } .landing-nav .nav-cta { min-height:34px; padding:0 10px; } .landing-hero { padding-top:40px; } .landing-hero h1 { font-size:clamp(35px,10vw,44px); } .landing-preview { padding:16px; border-radius:15px; } .landing-preview-label { max-width:115px; text-align:right; } .landing-steps,.landing-feature-grid { grid-template-columns:1fr; } .landing-step,.landing-feature { padding:17px; } .landing-section { padding:48px 0; } .landing-section-heading { margin-bottom:23px; } .landing-footer-row { align-items:flex-start; flex-direction:column; } .landing-footer-links { gap:14px; } }
@media (max-width:400px) { .auth-page:not(.landing-page) { padding-left:11px; padding-right:11px; } .form-row { align-items:flex-start; flex-direction:column; gap:8px; } }
@media (prefers-reduced-motion:reduce) { *,*::before,*::after { animation-duration:.01ms!important; transition-duration:.01ms!important; } }
"""

STYLE = STYLE.replace("__REE_BRAND_MARK__", BRAND_MARK_DATA_URI)


def _notice(message: str, kind: str) -> str:
    if not message:
        return ""
    return f'<div class="notice {kind}" role="{"alert" if kind == "error" else "status"}">{html.escape(message)}</div>'


def _policy_html(filename: str) -> str:
    raw = (ROOT / "policies" / filename).read_text(encoding="utf-8")
    result = []
    in_list = False
    for line in raw.splitlines():
        clean = line.strip()
        if clean.startswith("# "):
            if in_list:
                result.append("</ul>")
                in_list = False
            result.append(f"<h1>{html.escape(clean[2:])}</h1>")
        elif clean.startswith("## "):
            if in_list:
                result.append("</ul>")
                in_list = False
            result.append(f"<h2>{html.escape(clean[3:])}</h2>")
        elif clean.startswith("- "):
            if not in_list:
                result.append("<ul>")
                in_list = True
            result.append(f"<li>{html.escape(clean[2:])}</li>")
        elif not clean:
            if in_list:
                result.append("</ul>")
                in_list = False
        elif clean.startswith("**Effective"):
            result.append(f"<p><strong>{html.escape(clean.replace('**', ''))}</strong></p>")
        else:
            if in_list:
                result.append("</ul>")
                in_list = False
            result.append(f"<p>{html.escape(clean)}</p>")
    if in_list:
        result.append("</ul>")
    return "".join(result)


def _shell(body: str, theme: str, api_url: str, csrf_cookie: str, landing: bool = False) -> str:
    theme = "dark" if theme == "dark" else "light"
    if landing:
        login_url = f"?auth_page=login&auth_theme={html.escape(theme)}"
        signup_url = f"?auth_page=signup&auth_theme={html.escape(theme)}"
        topbar = f'''<header class="auth-topbar" id="top"><a class="brand" href="#top" aria-label="REE home">REE</a><nav class="landing-nav" aria-label="Main navigation"><a class="nav-home" href="#top">Home</a><a href="#how-it-works">How It Works</a><a href="#features">Features</a><a href="#about">About</a><a class="nav-login" href="{login_url}" target="_top">Login</a><a class="nav-cta" href="{signup_url}" target="_top">Get Started</a></nav><button class="theme-button" type="button" id="themeToggle" aria-label="Toggle light and dark theme">{ 'Use light theme' if theme == 'dark' else 'Use dark theme' }</button></header>'''
    else:
        topbar = f'''<header class="auth-topbar"><a class="brand" href="?auth_page=landing" target="_top" aria-label="REE home">REE</a><button class="theme-button" type="button" id="themeToggle" aria-label="Toggle light and dark theme">{ 'Use light theme' if theme == 'dark' else 'Use dark theme' }</button></header>'''
    wrapper_class = "auth-page landing-page" if landing else "auth-page"
    document = f"""<!doctype html><html lang="en" data-theme="{theme}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><style>{STYLE}</style></head><body><div class="{wrapper_class}">{topbar}<main class="shell">{body}</main></div><script>
const root=document.documentElement;
const themeButton=document.getElementById('themeToggle');
const applyTheme=(value)=>{{const next=value==='dark'?'dark':'light';root.dataset.theme=next;document.querySelectorAll('input[name="theme"]').forEach(x=>x.value=next);themeButton.textContent=next==='dark'?'Use light theme':'Use dark theme';document.querySelectorAll('a[href*="auth_page="]').forEach(a=>{{try{{const u=new URL(a.href,parent.location.href);u.searchParams.set('auth_theme',next);a.href=u.href}}catch(e){{}}}});try{{const u=new URL(parent.location.href);u.searchParams.set('auth_theme',next);parent.history.pushState(parent.history.state,'',u.pathname+u.search+u.hash);parent.dispatchEvent(new PopStateEvent('popstate',{{state:parent.history.state}}))}}catch(e){{}}}};
themeButton.addEventListener('click',()=>applyTheme(root.dataset.theme==='dark'?'light':'dark'));
const hostScrollTo=(id,updateHash=true)=>{{const target=document.getElementById(id);if(!target)return;try{{const frame=parent.document.querySelector('iframe.stIFrame');const scroller=parent.document.querySelector('[data-testid="stMain"]')||parent.document.scrollingElement;if(updateHash){{const u=new URL(parent.location.href);u.hash=id?encodeURIComponent(id):'';parent.history.pushState(parent.history.state,'',u.pathname+u.search+u.hash)}}const frameTop=frame?frame.getBoundingClientRect().top:0;const scrollRect=scroller.getBoundingClientRect?scroller.getBoundingClientRect():{{top:0}};const top=scroller.scrollTop+frameTop-scrollRect.top+target.getBoundingClientRect().top;scroller.scrollTo({{top:Math.max(0,top),behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'}})}}catch(e){{}}}};
document.addEventListener('click',event=>{{const anchor=event.target.closest('a[href]');if(!anchor)return;const raw=anchor.getAttribute('href')||'';if(raw.startsWith('#')){{event.preventDefault();hostScrollTo(decodeURIComponent(raw.slice(1)));return}}if(anchor.target==='_top'){{let url;try{{url=new URL(anchor.href,parent.location.href)}}catch(e){{return}}if(url.origin!==parent.location.origin)return;event.preventDefault();const current=parent.location.pathname+parent.location.search+parent.location.hash;const next=url.pathname+url.search+url.hash;if(next===current)return;parent.history.pushState(parent.history.state,'',next);parent.dispatchEvent(new PopStateEvent('popstate',{{state:parent.history.state}}))}}}},true);
if(document.querySelector('.landing-site')&&parent.location.hash){{const restoreHash=()=>hostScrollTo(decodeURIComponent(parent.location.hash.slice(1)),false);requestAnimationFrame(()=>setTimeout(restoreHash,80))}}
if(location.search.includes('token=')){{const safeUrl=new URL(location.href);safeUrl.searchParams.delete('token');history.replaceState(null,'',safeUrl.pathname+safeUrl.search+safeUrl.hash)}}
document.querySelectorAll('form').forEach(form=>{{const csrf=form.querySelector('input[name="csrf_token"]');if(csrf){{const entry=document.cookie.split('; ').find(x=>x.startsWith('{csrf_cookie}='));if(entry)csrf.value=decodeURIComponent(entry.slice(entry.indexOf('=')+1))}}const submit=form.querySelector('button[type="submit"]');form.addEventListener('submit',event=>{{if(form.elements.confirm_password&&form.elements.password&&form.elements.password.value!==form.elements.confirm_password.value){{event.preventDefault();const error=form.querySelector('.field-error');if(error)error.textContent='Passwords do not match.';form.elements.confirm_password.focus();return}}if(form.id==='signupForm'){{try{{sessionStorage.setItem('ree.signup',JSON.stringify({{full_name:form.elements.full_name.value,email:form.elements.email.value,department:form.elements.department.value,terms_accepted:form.elements.terms_accepted.checked,privacy_accepted:form.elements.privacy_accepted.checked}}))}}catch(e){{}}}}if(submit){{submit.disabled=true;submit.innerHTML='<span class="spinner" aria-hidden="true"></span>One moment…';submit.setAttribute('aria-busy','true')}}}})}});
let saved=null;try{{saved=sessionStorage.getItem('ree.signup')}}catch(e){{}}if(saved&&document.getElementById('signupForm')){{try{{const values=JSON.parse(saved);for(const key of ['full_name','email','department'])if(values[key])document.getElementById('signupForm').elements[key].value=values[key];for(const key of ['terms_accepted','privacy_accepted'])if(values[key])document.getElementById('signupForm').elements[key].checked=true}}catch(e){{}}}}if(document.getElementById('signupForm')&&!location.search.includes('auth_error=')){{try{{sessionStorage.removeItem('ree.signup')}}catch(e){{}}}}
const submitThroughHost=form=>{{const hostForm=parent.document.createElement('form');hostForm.method=form.method||'post';hostForm.action=form.action;hostForm.target='_self';hostForm.enctype=form.enctype||'application/x-www-form-urlencoded';for(const [name,value] of new FormData(form).entries()){{if(typeof value==='string'){{const input=parent.document.createElement('input');input.type='hidden';input.name=name;input.value=value;hostForm.appendChild(input)}}}}parent.document.body.appendChild(hostForm);hostForm.submit()}};
document.querySelectorAll('form[target="_top"]').forEach(form=>form.addEventListener('submit',event=>{{if(event.defaultPrevented)return;event.preventDefault();try{{submitThroughHost(form)}}catch(error){{const panel=form.closest('.form-panel');const notice=panel?.querySelector('.notice')||document.createElement('div');notice.className='notice error';notice.setAttribute('role','alert');notice.textContent='The request could not be sent. Please try again.';if(!notice.parentNode)form.before(notice)}}}}));
document.querySelectorAll('[data-password-toggle]').forEach(button=>{{button.innerHTML='__EYE_OPEN__';button.addEventListener('click',()=>{{const input=document.getElementById(button.dataset.passwordToggle);const visible=input.type==='password';input.type=visible?'text':'password';button.innerHTML=visible?'__EYE_CLOSED__':'__EYE_OPEN__';button.setAttribute('aria-label',visible?'Hide password':'Show password');button.setAttribute('aria-pressed',visible?'true':'false')}})}});
if(document.querySelector('.landing-site')){{const setFrameHeight=()=>{{const height=Math.ceil(document.documentElement.scrollHeight);const frame=parent.document.querySelector('iframe.stIFrame');if(frame){{frame.style.height=height+'px';frame.height=String(height)}}}};setFrameHeight();new ResizeObserver(setFrameHeight).observe(document.documentElement)}}
</script></body></html>"""
    return (
        document.replace("__API_BASE__", html.escape(api_url, quote=True))
        .replace("__EYE_OPEN__", EYE_OPEN)
        .replace("__EYE_CLOSED__", EYE_CLOSED)
    )


def render(page: str, api_url: str, theme: str = "light", error: str = "", notice: str = "", reset_token: str = "", smtp_available: bool = False, csrf_cookie: str = "ree_csrf") -> tuple[str, int]:
    error_text = ERRORS.get(error, "")
    notice_text = NOTICES.get(notice, "")
    error_block = _notice(error_text, "error")
    notice_block = _notice(notice_text, "success")
    theme_hidden = f'<input type="hidden" name="theme" value="{html.escape(theme)}">'
    app_base = html.escape(api_url, quote=True)

    if page == "landing":
        signup_url = f"?auth_page=signup&auth_theme={html.escape(theme)}"
        body = f"""<div class="landing-site">
        <section class="landing-hero" aria-labelledby="landing-title"><div class="landing-container landing-hero-grid"><div><p class="landing-eyebrow">Upload. Ask. Discover.</p><h1 id="landing-title">Your documents. Your knowledge. Instant answers.</h1><p class="landing-hero-copy">Turn your team's documents into a searchable knowledge workspace. Ask questions in natural language and get clear answers grounded in relevant passages, with source citations to help you verify what you find.</p><div class="landing-actions"><a class="button" href="{signup_url}" target="_top">Get Started <span aria-hidden="true">→</span></a><a class="button-secondary" href="#how-it-works">How It Works</a></div></div>
        <aside class="landing-preview" aria-label="Illustrative AI search preview"><div class="landing-preview-head"><div class="landing-preview-brand"><span class="landing-spark"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 3 1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3Z"/><path d="m19 15 .8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15Z"/></svg></span>Ask REE</div><span class="landing-preview-label">AI Knowledge Assistant</span></div><p class="landing-question">How can I find the right information in our documents?</p><p class="landing-answer"><span class="landing-answer-mark" aria-hidden="true">✦</span><span>REE searches your private workspace, then provides a concise response grounded in relevant document passages.</span></p><p class="landing-source-note">Source citations help you verify the answer in its original context.</p><p class="landing-preview-caption">Illustrative product preview · no company documents or private data shown</p></aside></div><svg class="landing-wave" viewBox="0 0 1440 80" preserveAspectRatio="none" aria-hidden="true"><path fill="currentColor" d="M0 40c180 42 300-22 480 6s300 12 480-10 300 14 480-4v48H0Z"/><path fill="currentColor" opacity=".55" d="M0 56c190-36 320 22 510 0s270-32 460-8 300 12 470-15v47H0Z"/></svg></section>
        <section id="how-it-works" class="landing-section" aria-labelledby="how-title"><div class="landing-container"><div class="landing-section-heading"><h2 id="how-title">From documents to answers</h2><p>Three simple steps to make your team's knowledge easier to use.</p></div><div class="landing-steps"><article class="landing-step"><span class="landing-step-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5"/><path d="M5 14v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4"/></svg></span><h3>Upload</h3><p>Upload documents to your private workspace.</p></article><article class="landing-step"><span class="landing-step-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/></svg></span><h3>Ask</h3><p>Ask a question naturally and let semantic search find relevant passages.</p></article><article class="landing-step"><span class="landing-step-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 3.5h7l5 5V20a1 1 0 0 1-1 1H7a2 2 0 0 1-2-2V5.5a2 2 0 0 1 2-2Z"/><path d="M14 3.5v5h5M8.5 14l2.3 2.3 4.7-4.7"/></svg></span><h3>Discover</h3><p>Review a grounded answer and follow its citations back to the source.</p></article></div></div></section>
        <section id="features" class="landing-section landing-features" aria-labelledby="features-title"><div class="landing-container"><div class="landing-section-heading"><h2 id="features-title">Knowledge work, made clearer</h2><p>Useful tools for finding and verifying information across your documents.</p></div><div class="landing-feature-grid"><article class="landing-feature"><span class="landing-feature-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5"/><path d="M5 14v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4"/></svg></span><h3>Document workspace</h3><p>Keep your uploaded documents together in one private knowledge space.</p></article><article class="landing-feature"><span class="landing-feature-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/></svg></span><h3>Semantic search</h3><p>Find relevant meaning across documents, even when wording differs.</p></article><article class="landing-feature"><span class="landing-feature-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 4.5 6v5.2c0 4.5 3.2 7.8 7.5 9.8 4.3-2 7.5-5.3 7.5-9.8V6L12 3Z"/><path d="m8.5 12 2.2 2.2 4.8-4.8"/></svg></span><h3>AI-powered answers</h3><p>Get concise responses grounded in retrieved knowledge from the workspace.</p></article><article class="landing-feature"><span class="landing-feature-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 3.5h7l5 5V20a1 1 0 0 1-1 1H7a2 2 0 0 1-2-2V5.5a2 2 0 0 1 2-2Z"/><path d="M14 3.5v5h5M8.5 13h7M8.5 16h5"/></svg></span><h3>Source citations</h3><p>See where an answer came from and check the original document yourself.</p></article><article class="landing-feature"><span class="landing-feature-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 4.5 6v5.2c0 4.5 3.2 7.8 7.5 9.8 4.3-2 7.5-5.3 7.5-9.8V6L12 3Z"/><path d="M9 12h6M12 9v6"/></svg></span><h3>Private workspace</h3><p>Your documents stay in your own searchable knowledge workspace.</p></article></div></div></section>
        <section class="landing-section landing-faq" aria-labelledby="faq-title"><div class="landing-container"><div class="landing-section-heading"><h2 id="faq-title">Frequently asked questions</h2><p>What to know before you get started.</p></div><div class="landing-faq-list"><details><summary>Are my documents private?</summary><p>Documents uploaded by one account are stored in that account's private workspace.</p></details><details><summary>How does REE answer questions?</summary><p>REE retrieves relevant passages from your private workspace and uses them to form an answer. Source references help you verify the result.</p></details><details><summary>Can I upload documents?</summary><p>Users can upload and search documents in their own private workspace.</p></details><details><summary>What if I need help or access?</summary><p>Contact your REE administrator for account or support questions.</p></details></div></div></section>
        <section id="about" class="landing-section"><div class="landing-container"><div class="landing-cta"><h2>Make your knowledge work for you.</h2><p>Get started with a secure, source-aware workspace.</p><a class="button-secondary" href="{signup_url}" target="_top">Get started with REE</a></div></div></section>
        <footer id="contact" class="landing-footer"><div class="landing-container"><div class="landing-footer-row"><span class="landing-footer-brand">REE</span><nav class="landing-footer-links" aria-label="Footer links"><a href="?auth_page=privacy&auth_theme={html.escape(theme)}" target="_top">Privacy Policy</a><a href="?auth_page=terms&auth_theme={html.escape(theme)}" target="_top">Terms &amp; Conditions</a><a href="#contact">Contact</a></nav></div><p class="landing-footer-note">For account access or support, contact your REE administrator.</p></div></footer></div>"""
        height = 900
    elif page == "login":
        body = f"""<section class="auth-layout"><div class="auth-intro"><a class="brand" href="?auth_page=landing" target="_top">REE</a><h1>Welcome back.</h1><p>Sign in to search your own documents and get grounded AI answers with source citations.</p></div><div class="form-panel"><h1>Sign in</h1><p class="form-lead">Use your REE account.</p>{notice_block}{error_block}<form class="auth-form" action="{app_base}/auth/login" method="post" target="_top">{theme_hidden}<div class="field"><label for="loginEmail">Email address</label><input id="loginEmail" name="email" type="email" autocomplete="username" placeholder="you@company.com" maxlength="254" required></div><div class="field"><label for="loginPassword">Password</label><div class="password-wrap"><input id="loginPassword" name="password" type="password" autocomplete="current-password" required><button class="show-password" type="button" data-password-toggle="loginPassword" aria-label="Show password" aria-pressed="false">Show</button></div></div><div class="form-row"><label class="check"><input type="checkbox" name="remember_me" value="true"><span>Remember me</span></label><a class="text-link" href="?auth_page=forgot&auth_theme={html.escape(theme)}" target="_top">Forgot password?</a></div><button class="button wide" type="submit">Sign In</button></form><p class="form-foot">New to REE? <a class="text-link" href="?auth_page=signup&auth_theme={html.escape(theme)}" target="_top">Create an account</a></p><a class="back-link" href="?auth_page=landing&auth_theme={html.escape(theme)}" target="_top">← Back to Home</a></div></section>"""
        height = 710
    elif page == "signup":
        body = f"""<section class="auth-layout"><div class="auth-intro"><a class="brand" href="?auth_page=landing" target="_top">REE</a><h1>Create your account.</h1><p>Create a standard account to upload documents to your private workspace and ask questions.</p></div><div class="form-panel"><h1>Create account</h1><p class="form-lead">Fields marked required must be completed.</p>{notice_block}{error_block}<form id="signupForm" class="auth-form" action="{app_base}/auth/register" method="post" target="_top">{theme_hidden}<div class="field"><label for="fullName">Full name <span aria-hidden="true">*</span></label><input id="fullName" name="full_name" type="text" minlength="2" maxlength="50" autocomplete="name" placeholder="Your full name" required></div><div class="field"><label for="signupEmail">Email address <span aria-hidden="true">*</span></label><input id="signupEmail" name="email" type="email" maxlength="254" autocomplete="email" placeholder="you@company.com" required></div><div class="field"><label for="department">Department <span>(optional)</span></label><input id="department" name="department" type="text" maxlength="120" autocomplete="organization-title" placeholder="Department"></div><div class="field"><label for="signupPassword">Password <span aria-hidden="true">*</span></label><div class="password-wrap"><input id="signupPassword" name="password" type="password" minlength="12" maxlength="1024" autocomplete="new-password" placeholder="At least 12 characters" required><button class="show-password" type="button" data-password-toggle="signupPassword" aria-label="Show password" aria-pressed="false">Show</button></div></div><div class="field"><label for="confirmPassword">Confirm password <span aria-hidden="true">*</span></label><div class="password-wrap"><input id="confirmPassword" name="confirm_password" type="password" minlength="12" maxlength="1024" autocomplete="new-password" required><button class="show-password" type="button" data-password-toggle="confirmPassword" aria-label="Show password" aria-pressed="false">Show</button></div><div id="confirmError" class="field-error" aria-live="polite"></div></div><div class="policy-checks"><label class="check"><input type="checkbox" name="terms_accepted" value="true" required><span>I accept the <a class="text-link" href="?auth_page=terms&auth_theme={html.escape(theme)}" target="_top">Terms and Conditions</a>.</span></label><label class="check"><input type="checkbox" name="privacy_accepted" value="true" required><span>I have read the <a class="text-link" href="?auth_page=privacy&auth_theme={html.escape(theme)}" target="_top">Privacy Policy</a>.</span></label></div><button class="button wide" type="submit">Create Account</button></form><p class="form-foot">Already have an account? <a class="text-link" href="?auth_page=login&auth_theme={html.escape(theme)}" target="_top">Sign in</a></p><a class="back-link" href="?auth_page=landing" target="_top">← Back to Home</a></div></section>"""
        height = 840
    elif page == "forgot":
        delivery_note = "" if smtp_available else _notice("Password reset email delivery is not configured. Contact your REE administrator.", "info")
        body = f"""<section class="auth-layout"><div class="auth-intro"><a class="brand" href="?auth_page=landing" target="_top">REE</a><h1>Get back into your account.</h1><p>Enter the email address for your REE account. Reset links expire and can only be used once.</p></div><div class="form-panel"><h1>Forgot password?</h1><p class="form-lead">We’ll send a reset link when email delivery is configured.</p>{notice_block}{error_block}{delivery_note}<form class="auth-form" action="{app_base}/auth/forgot-password" method="post" target="_top">{theme_hidden}<div class="field"><label for="forgotEmail">Email address</label><input id="forgotEmail" name="email" type="email" maxlength="254" autocomplete="email" placeholder="you@company.com" required></div><button class="button wide" type="submit">Send Reset Link</button></form><p class="form-foot"><a class="text-link" href="?auth_page=login&auth_theme={html.escape(theme)}" target="_top">Return to sign in</a></p><a class="back-link" href="?auth_page=landing" target="_top">← Back to Home</a></div></section>"""
        height = 650
    elif page == "reset":
        body = f"""<section class="auth-layout"><div class="auth-intro"><a class="brand" href="?auth_page=landing" target="_top">REE</a><h1>Choose a new password.</h1><p>Your reset link expires after a short time and can be used only once.</p></div><div class="form-panel"><h1>Reset password</h1><p class="form-lead">Use at least 12 characters.</p>{error_block}<form id="resetForm" class="auth-form" action="{app_base}/auth/reset-password" method="post" target="_top">{theme_hidden}<input type="hidden" name="token" value="{html.escape(reset_token, quote=True)}"><div class="field"><label for="resetPassword">New password</label><div class="password-wrap"><input id="resetPassword" name="password" type="password" minlength="12" maxlength="1024" autocomplete="new-password" required><button class="show-password" type="button" data-password-toggle="resetPassword" aria-label="Show password" aria-pressed="false">Show</button></div></div><div class="field"><label for="resetConfirm">Confirm new password</label><div class="password-wrap"><input id="resetConfirm" name="confirm_password" type="password" minlength="12" maxlength="1024" autocomplete="new-password" required><button class="show-password" type="button" data-password-toggle="resetConfirm" aria-label="Show password" aria-pressed="false">Show</button></div><div id="confirmError" class="field-error" aria-live="polite"></div></div><button class="button wide" type="submit">Update Password</button></form><p class="form-foot"><a class="text-link" href="?auth_page=login&auth_theme={html.escape(theme)}" target="_top">Return to sign in</a></p></div></section><script>document.getElementById('resetForm').addEventListener('submit',e=>{{const f=e.currentTarget;if(f.elements.password.value!==f.elements.confirm_password.value){{e.preventDefault();document.getElementById('confirmError').textContent='Passwords do not match.'}}}});</script>"""
        height = 650
    elif page in {"terms", "privacy"}:
        filename = "terms.md" if page == "terms" else "privacy.md"
        body = f"""<article class="policy-page">{_policy_html(filename)}<p><a class="text-link" href="?auth_page=signup&auth_theme={html.escape(theme)}" target="_top">Return to account creation</a></p></article>"""
        height = 900
    else:
        body = f"""<section class="auth-layout"><div class="auth-intro"><a class="brand" href="?auth_page=landing" target="_top">REE</a><h1>Authentication service unavailable.</h1><p>Start the REE FastAPI service and try again.</p></div><div class="form-panel"><h1>Try again</h1><p class="form-lead">The authentication API did not respond.</p>{error_block}<a class="button wide" href="?auth_page=login" target="_top">Return to Sign In</a><a class="back-link" href="?auth_page=landing" target="_top">← Back to Home</a></div></section>"""
        height = 600

    return _shell(body, theme, api_url, csrf_cookie, landing=(page == "landing")), height


def logout_form(api_url: str, theme: str, csrf_cookie: str = "ree_csrf") -> str:
    return f'''<!doctype html><html><head><meta charset="utf-8"><style>
    *{{box-sizing:border-box}}body{{margin:0;padding:8px;background:transparent;color:var(--text,#13233B);font:14px Inter,"Segoe UI",sans-serif}}
    button{{height:40px;padding:0 17px;border:0;border-radius:8px;background:#315EDB;color:#fff;font:600 14px Inter,"Segoe UI",sans-serif;cursor:pointer}}
    button:disabled{{opacity:.7;cursor:progress}}
    </style></head><body><form action="{html.escape(api_url, quote=True)}/auth/logout" method="post" target="_top">
    <input type="hidden" name="theme" value="{html.escape(theme, quote=True)}"><input type="hidden" name="csrf_token" value="">
    <button type="submit">Sign Out</button></form><script>
    const cookie=document.cookie.split('; ').find(x=>x.startsWith('{html.escape(csrf_cookie, quote=True)}='));
    if(cookie)document.querySelector('[name="csrf_token"]').value=decodeURIComponent(cookie.slice(cookie.indexOf('=')+1));
    const logoutForm=document.querySelector('form');
    logoutForm.addEventListener('submit',()=>{{const b=document.querySelector('button');b.disabled=true;b.textContent='Signing out…'}});
    logoutForm.addEventListener('submit',event=>{{if(event.defaultPrevented)return;event.preventDefault();try{{const hostForm=parent.document.createElement('form');hostForm.method='post';hostForm.action=logoutForm.action;hostForm.target='_self';hostForm.enctype='application/x-www-form-urlencoded';for(const [name,value] of new FormData(logoutForm).entries()){{const input=parent.document.createElement('input');input.type='hidden';input.name=name;input.value=value;hostForm.appendChild(input)}}parent.document.body.appendChild(hostForm);hostForm.submit()}}catch(error){{const b=document.querySelector('button');b.disabled=false;b.textContent='Sign Out'}}}});
    </script></body></html>'''
