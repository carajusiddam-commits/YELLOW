from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from datetime import time as dtime
from html import escape
from pathlib import Path
import base64
import hashlib
import hmac
import io
import json
import re
import secrets
import sqlite3
import threading
import time
from typing import Callable, NamedTuple
import pandas as pd
import requests
import streamlit as st
from dhanhq import DhanContext, dhanhq

st.set_page_config(
    page_title="YELLOW CANDLE — Live DhanHQ Auto-Trading Bot",
    page_icon="🟡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# =============================================================================
# LOGIN GATE:  open link -> login page -> Dhan credentials -> dashboard
# =============================================================================
APP_DIR = Path(__file__).resolve().parent
USERS_DB = APP_DIR / "lq_users.db"
COOKIE_NAME = "lq_session"
KEEP_SECONDS = 7 * 24 * 3600
MAX_FAILS, LOCK_SECONDS = 5, 300
IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_TRUEIP_PROXY = "http://u1587_7f881963:ywlbWyRzOvlS4Jq8@ipv6-mumbai.trueip.in:11587"
MAX_CE_PER_DAY = 20
MAX_PE_PER_DAY = 20
MAX_TRADES_PER_DAY = 40
DEFAULT_MAX_ENTRY_AMOUNT = 50000.0
DEFAULT_TARGET_AMOUNT = 15000.0
DEFAULT_MAX_PROFIT_AMOUNT = 15000.0
DEFAULT_MAX_DAILY_LOSS = 5000.0
DEFAULT_TRAIL_TRIGGER_PROFIT = 5000.0
DEFAULT_TRAIL_LOCK_PROFIT = 3500.0
DEFAULT_FAST_SL_PROFIT_GATE = 1000.0
DEFAULT_FAST_SL_MAX_LOSS = 1000.0

AUTH_CSS = """
<style>
#MainMenu, footer, [data-testid="stDecoration"], [data-testid="stAppDeployButton"], [data-testid="InputInstructions"] { display: none !important; }
header[data-testid="stHeader"] { background: transparent !important; }
.stApp { background: linear-gradient(135deg, #F8FAFC 0%, #EEF2F8 100%) !important; }
[data-testid="stMainBlockContainer"] { max-width: 1448px; padding: 3.5rem 24px 1.5rem 24px; }
.lq-hero { background: linear-gradient(160deg, #08183A 0%, #0D2557 55%, #123C82 100%); border: 1px solid #56617A;
    border-radius: 24px; padding: 40px 40px; min-height: 645px; box-shadow: 0 18px 45px rgba(15, 23, 42, 0.18); color: #FFFFFF; }
.lq-hero .badge { display: inline-block; padding: 8px 22px; border-radius: 999px; border: 1px solid rgba(229, 193, 88, 0.45);
    background: rgba(229, 193, 88, 0.12); color: #F3D27E; font-size: 14px; font-weight: 700; letter-spacing: 0.08em; }
.lq-hero .headline { margin: 52px 0 22px 0; font-size: clamp(32px, 3.1vw, 52px); font-weight: 800; line-height: 1.27; letter-spacing: -0.01em; color: #FFFFFF; }
.lq-hero .headline span { display: block; color: #E5C158; }
.lq-hero .tagline { font-size: 19px; color: #D5DEEE; margin-bottom: 28px; }
.lq-hero .chips { display: flex; flex-wrap: wrap; gap: 15px; margin-bottom: 30px; }
.lq-hero .signal { padding: 13px 18px; border-radius: 12px; border: 1px solid rgba(255, 255, 255, 0.14);
    background: rgba(255, 255, 255, 0.06); font-size: 14px; color: #E8EEF8; }
.lq-hero .bull { color: #34D399; font-weight: 700; } .lq-hero .bear { color: #FB7185; font-weight: 700; }
.lq-hero .principles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 15px; }
.lq-hero .principle { padding: 18px; border-radius: 16px; border: 1px solid rgba(229, 193, 88, 0.26); background: rgba(255, 255, 255, 0.05); }
.lq-hero .principle small { display: block; color: #E5C158; font-size: 13px; font-weight: 700; letter-spacing: 0.08em; margin-bottom: 8px; }
.lq-hero .principle b { font-size: 18px; color: #FFFFFF; }
.lq-welcome { background: #FFFFFF; border-radius: 24px; padding: 38px 35px 46px 35px; box-shadow: 0 12px 34px rgba(15, 23, 42, 0.08); }
.lq-welcome .row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.lq-welcome .brand { font-size: 19px; font-weight: 800; letter-spacing: 0.04em; color: #0B1F4B; }
.lq-welcome .secure { font-size: 13px; font-weight: 700; color: #1D4ED8; background: #EFF6FF; border: 1px solid #BFDBFE; border-radius: 999px; padding: 5px 13px; }
.lq-welcome .title { font-size: 30px; font-weight: 800; color: #0B1F4B; line-height: 1.3; }
.lq-welcome .sub { font-size: 16px; color: #64748B; margin-top: 8px; }
[data-testid="stTabs"] [role="tablist"] { gap: 26px; }
[data-testid="stTabs"] [role="tablist"]::after { background: #E2E8F0 !important; }
[data-testid="stTabs"] [role="tab"] p { color: #1E293B; font-size: 16px; }
[data-testid="stTabs"] [role="tab"][aria-selected="true"] p { color: #C0394B; }
.react-aria-SelectionIndicator { background: #C0394B !important; }
[data-testid="stForm"] { border: 1px solid #DCE3EC; border-radius: 12px; padding: 24px 19px 19px 19px; }
[data-testid="stForm"] [data-testid="stVerticalBlock"] { gap: 1.4rem; }
[data-testid="stForm"] label p { color: #1E293B !important; font-size: 16px; }
[data-testid="stTextInputRootElement"] { background: #F8FAF9 !important; border: 1px solid #D8DEE8 !important; border-radius: 12px !important; min-height: 50px; }
[data-testid="stTextInputRootElement"]:focus-within { border-color: #1D4ED8 !important; }
[data-testid="stTextInputRootElement"] * { background-color: transparent !important; }
[data-testid="stTextInputRootElement"] input { color: #0F172A !important; -webkit-text-fill-color: #0F172A !important; caret-color: #0F172A; font-size: 16px; padding-left: 15px; }
[data-testid="stTextInputRootElement"] input::placeholder { color: #8A94A6 !important; -webkit-text-fill-color: #8A94A6 !important; }
[data-testid="stTextInputRootElement"] button, [data-testid="stTextInputRootElement"] svg { color: #334155 !important; }
[data-testid="stFormSubmitButton"] button { width: 100%; min-height: 54px; border-radius: 14px; border: 1px solid #C9A54A !important;
    background: linear-gradient(100deg, #0B2259 0%, #1D4ED8 100%) !important; box-shadow: 0 8px 20px rgba(29, 78, 216, 0.24); }
[data-testid="stFormSubmitButton"] button p { color: #FFFFFF !important; font-size: 16px; font-weight: 600; }
.st-key-lq_logout button { background: #FFFFFF !important; border: 1px solid #CBD5E1 !important; }
.st-key-lq_logout button p { color: #334155 !important; }
.lq-msg { border-radius: 10px; padding: 11px 14px; font-size: 14px; margin-top: 6px; }
.lq-msg.error { background: #FEF2F2; border: 1px solid #FECACA; color: #991B1B; }
.lq-msg.ok { background: #ECFDF5; border: 1px solid #A7F3D0; color: #065F46; }
.lq-footer { border-top: 1px solid #E2E8F0; margin-top: 30px; padding-top: 22px; text-align: center; }
.lq-footer b { display: block; font-size: 14px; letter-spacing: 0.1em; color: #0B1F4B; margin-bottom: 9px; }
.lq-footer span { font-size: 15px; color: #475569; }
@media (max-width: 640px) { .lq-hero { min-height: 0; padding: 26px 20px; } .lq-hero .headline { margin-top: 28px; }
    .lq-hero .principles { grid-template-columns: 1fr; } }
</style>
"""

HERO_HTML = """
<div class="lq-hero">
  <div class="badge">🟡 YELLOW CANDLE • INSTITUTIONAL ALGO SUITE</div>
  <div class="headline">TRADE SMARTER.<span>TRADE WITH DISCIPLINE.</span></div>
  <div class="tagline">Daily CE &amp; PE Fixed Strikes (₹125–₹150). Risk-Sized Lots &amp; Fixed ₹15k Target.</div>
  <div class="chips">
    <div class="signal"><span class="bull">▲ DAILY CE + PE</span> • Range ₹125–₹150</div>
    <div class="signal"><span class="bear">▼ RISK LOT SIZING</span> • Target ₹15,000 Fixed</div>
  </div>
  <div class="principles">
    <div class="principle"><small>PRINCIPLE 01</small><b>Trade Less.</b></div>
    <div class="principle"><small>PRINCIPLE 02</small><b>Wait More.</b></div>
    <div class="principle"><small>PRINCIPLE 03</small><b>Protect Capital.</b></div>
  </div>
</div>
"""

FOOTER_HTML = """
<div class="lq-footer">
  <b>TRADE LESS • WAIT MORE • PROTECT CAPITAL</b>
  <span>YELLOW CANDLE AUTO-TRADING BOT | Intelligent Trading Ecosystem • © 2026. All rights reserved.</span>
</div>
"""


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def welcome_card(badge: str, title: str, subtitle: str) -> str:
    return (
        f'<div class="lq-welcome"><div class="row"><span class="brand">🟡 YELLOW CANDLE BOT</span><span class="secure">{badge}</span></div>'
        f'<div class="title">{title}</div><div class="sub">{subtitle}</div></div>'
    )


def show_message(text: str, kind: str = "error"):
    st.html(f'<div class="lq-msg {kind}">{escape(text)}</div>')


def app_secret(name: str) -> str:
    try:
        return str(st.secrets.get(name, ""))
    except Exception:
        return ""


@contextmanager
def users_db():
    con = sqlite3.connect(USERS_DB, timeout=10)
    try:
        with con:
            con.execute("CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY COLLATE NOCASE, salt BLOB, pw_hash BLOB)")
            con.execute("CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id TEXT, expires REAL)")
            con.execute(
                "CREATE TABLE IF NOT EXISTS dhan_creds ("
                "user_id TEXT PRIMARY KEY COLLATE NOCASE, "
                "client_id TEXT NOT NULL, "
                "access_token TEXT NOT NULL, "
                "proxy_url TEXT NOT NULL DEFAULT '', "
                "updated_at REAL NOT NULL)"
            )
            cols = {r[1] for r in con.execute("PRAGMA table_info(dhan_creds)").fetchall()}
            if "proxy_url" not in cols:
                con.execute("ALTER TABLE dhan_creds ADD COLUMN proxy_url TEXT NOT NULL DEFAULT ''")
            yield con
    finally:
        con.close()


def save_dhan_creds(user_id: str, client_id: str, access_token: str, proxy_url: str = ""):
    if not user_id or not client_id or not access_token:
        return
    clean_proxy = (proxy_url or st.session_state.get("trueip_proxy_url") or DEFAULT_TRUEIP_PROXY).strip()
    with users_db() as con:
        con.execute(
            "INSERT INTO dhan_creds (user_id, client_id, access_token, proxy_url, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET client_id=excluded.client_id, access_token=excluded.access_token, "
            "proxy_url=excluded.proxy_url, updated_at=excluded.updated_at",
            (user_id, client_id.strip(), access_token.strip(), clean_proxy, time.time()),
        )


def save_proxy_only(user_id: str, proxy_url: str):
    if not user_id:
        return
    with users_db() as con:
        con.execute(
            "UPDATE dhan_creds SET proxy_url = ?, updated_at = ? WHERE user_id = ?",
            (proxy_url.strip(), time.time(), user_id),
        )


def load_saved_dhan_creds(user_id: str) -> tuple[str, str, str]:
    if not user_id:
        return "", "", DEFAULT_TRUEIP_PROXY
    with users_db() as con:
        row = con.execute("SELECT client_id, access_token, proxy_url FROM dhan_creds WHERE user_id = ?", (user_id,)).fetchone()
    if row:
        saved_proxy = str(row[2] or "").strip() or DEFAULT_TRUEIP_PROXY
        return str(row[0] or ""), str(row[1] or ""), saved_proxy
    return "", "", DEFAULT_TRUEIP_PROXY


def clear_saved_dhan_creds(user_id: str):
    if not user_id:
        return
    with users_db() as con:
        con.execute("DELETE FROM dhan_creds WHERE user_id = ?", (user_id,))


def get_token_expiry_info(token: str) -> dict:
    if not token or token.count(".") < 2:
        return {"status": "unknown", "exp_dt": None, "message": ""}
    try:
        payload_b64 = token.split(".")[1]
        payload_b64 += "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64.encode()).decode("utf-8"))
        exp_ts = payload.get("exp")
        if not exp_ts:
            return {"status": "unknown", "exp_dt": None, "message": ""}
        exp_dt = datetime.fromtimestamp(float(exp_ts), IST).replace(tzinfo=None)
        rem_secs = (exp_dt - now_ist()).total_seconds()
        if rem_secs <= 0:
            return {
                "status": "expired",
                "exp_dt": exp_dt,
                "message": f"Dhan Access Token EXPIRED at {exp_dt:%d %b %Y %H:%M:%S} IST! Generate a new token on Dhan Web and update it.",
            }
        if rem_secs <= 7200:
            mins = max(1, int(rem_secs // 60))
            return {
                "status": "expiring_soon",
                "exp_dt": exp_dt,
                "message": f"Token Expiry Reminder: Your Dhan Access Token expires in ~{mins} mins ({exp_dt:%H:%M:%S} IST).",
            }
        return {
            "status": "valid",
            "exp_dt": exp_dt,
            "message": f"Token valid until {exp_dt:%d %b %Y %H:%M:%S} IST",
        }
    except Exception:
        return {"status": "unknown", "exp_dt": None, "message": ""}


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def same_text(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


@st.cache_resource
def failed_attempts() -> dict:
    return {}


def is_locked(key: str) -> bool:
    recent = [t for t in failed_attempts().get(key, []) if time.time() - t < LOCK_SECONDS]
    failed_attempts()[key] = recent
    return len(recent) >= MAX_FAILS


def note_failure(key: str):
    failed_attempts().setdefault(key, []).append(time.time())


def check_login(user_id: str, password: str):
    admin_id, admin_pw = app_secret("ADMIN_USER_ID"), app_secret("ADMIN_PASSWORD")
    if admin_id and admin_pw and user_id.lower() == admin_id.lower():
        return admin_id if same_text(password, admin_pw) else None
    with users_db() as con:
        row = con.execute("SELECT user_id, salt, pw_hash FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if row and hmac.compare_digest(hash_password(password, row[1]), row[2]):
        return row[0]
    return None


def register_user(user_id: str, password: str, confirm: str, invite: str):
    code = app_secret("INVITE_CODE")
    if not code:
        return "Registration is closed. Add INVITE_CODE in the app secrets to open it."
    if is_locked("invite-code"):
        return "Too many wrong invite codes. Try again in 5 minutes."
    if not same_text(invite, code):
        note_failure("invite-code")
        return "Wrong invite code."
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,32}", user_id):
        return "User ID must be 3-32 characters: letters, numbers, dot, underscore or hyphen."
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if password != confirm:
        return "The two passwords do not match."
    if user_id.lower() == app_secret("ADMIN_USER_ID").lower():
        return "This User ID is already taken."
    salt = secrets.token_bytes(16)
    try:
        with users_db() as con:
            con.execute("INSERT INTO users VALUES (?, ?, ?)", (user_id, salt, hash_password(password, salt)))
    except sqlite3.IntegrityError:
        return "This User ID is already taken."
    return None


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hydrate_user_dhan(user_id: str):
    saved_cid, saved_tok, saved_proxy = load_saved_dhan_creds(user_id)
    if saved_proxy and not st.session_state.get("trueip_proxy_url"):
        st.session_state["trueip_proxy_url"] = saved_proxy
    if "dhan_client_id" not in st.session_state or "dhan_access_token" not in st.session_state:
        if saved_cid and saved_tok:
            st.session_state["dhan_client_id"] = saved_cid
            st.session_state["dhan_access_token"] = saved_tok


def start_session(user_id: str, keep: bool):
    st.session_state["lq_user"] = user_id
    hydrate_user_dhan(user_id)
    if keep:
        token = secrets.token_urlsafe(32)
        with users_db() as con:
            con.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
            con.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_hash(token), user_id, time.time() + KEEP_SECONDS))
        st.session_state["lq_token_hash"] = token_hash(token)
        st.session_state["lq_cookie"] = (token, KEEP_SECONDS)


def restore_session():
    token = st.context.cookies.get(COOKIE_NAME)
    if not token:
        return
    with users_db() as con:
        row = con.execute("SELECT user_id FROM sessions WHERE token_hash = ? AND expires > ?", (token_hash(token), time.time())).fetchone()
    if row:
        st.session_state["lq_user"] = row[0]
        st.session_state["lq_token_hash"] = token_hash(token)
        hydrate_user_dhan(row[0])


def sync_cookie():
    pending = st.session_state.pop("lq_cookie", None)
    if pending is None:
        return
    token, max_age = pending
    st.html(
        f"<script>document.cookie = '{COOKIE_NAME}={token}; Path=/; Max-Age={max_age}; SameSite=Lax'"
        " + (location.protocol === 'https:' ? '; Secure' : '');</script>",
        unsafe_allow_javascript=True,
    )


def disconnect_dhan(forget_saved: bool = False):
    worker = st.session_state.pop("worker", None)
    if worker:
        worker.stop()
    feed = st.session_state.pop("feed", None)
    if feed:
        feed.stop()
    if forget_saved and st.session_state.get("lq_user"):
        clear_saved_dhan_creds(st.session_state["lq_user"])
    for key in ("dhan_client_id", "dhan_access_token", "paper_orders", "real_orders", "placed_real_keys"):
        st.session_state.pop(key, None)
    st.session_state["real_trade_on"] = False
    st.session_state["paper_trade_on"] = True


def logout():
    saved = st.session_state.pop("lq_token_hash", None)
    if saved:
        with users_db() as con:
            con.execute("DELETE FROM sessions WHERE token_hash = ?", (saved,))
    st.session_state.pop("lq_user", None)
    disconnect_dhan(forget_saved=False)
    st.session_state["lq_cookie"] = ("", 0)


def verify_dhan(client_id: str, access_token: str):
    if not client_id or not access_token:
        return "Enter both the Client ID and the Access Token."
    try:
        res = dhanhq(DhanContext(client_id, access_token)).get_fund_limits()
    except Exception as e:
        return f"Could not reach Dhan: {e}"
    if isinstance(res, dict) and res.get("status") == "success":
        return None
    remarks = res.get("remarks") if isinstance(res, dict) else res
    if isinstance(remarks, dict):
        remarks = remarks.get("error_message") or remarks.get("error_type")
    return f"Dhan did not accept these details ({remarks or 'no reason given'}). If the token has expired, generate a new one in Dhan."


def render_login_page():
    st.html(AUTH_CSS)
    left, right = st.columns([1.16, 1], gap="large")
    with left:
        st.html(HERO_HTML)
    with right:
        st.html(welcome_card("SECURE ACCESS", "Welcome Back!", "Access your Yellow Candle trading dashboard."))
        login_tab, register_tab = st.tabs(["Login", "Register New User"])
        with login_tab:
            with st.form("lq_login_form"):
                user_id = st.text_input("User ID", placeholder="Enter your User ID", autocomplete="username").strip()
                password = st.text_input("Password", type="password", placeholder="Enter your Password", autocomplete="current-password")
                keep = st.checkbox("Keep session active on this device", value=True)
                submitted = st.form_submit_button("LOGIN", width="stretch")
            if submitted:
                key = user_id.lower()
                if not user_id or not password:
                    show_message("Enter your User ID and Password.")
                elif is_locked(key):
                    show_message("Too many wrong attempts. Try again in 5 minutes.")
                else:
                    found = check_login(user_id, password)
                    if found:
                        failed_attempts().pop(key, None)
                        start_session(found, keep)
                        st.rerun()
                    note_failure(key)
                    show_message("Wrong User ID or Password.")
        with register_tab:
            with st.form("lq_register_form"):
                new_id = st.text_input("New User ID", placeholder="Choose a User ID", autocomplete="off").strip()
                new_pw = st.text_input("New Password", type="password", placeholder="At least 8 characters", autocomplete="new-password")
                confirm = st.text_input("Confirm Password", type="password", placeholder="Type the password again", autocomplete="new-password")
                invite = st.text_input("Invite Code", type="password", placeholder="Ask the app owner", autocomplete="off")
                registered = st.form_submit_button("REGISTER", width="stretch")
            if registered:
                error = register_user(new_id, new_pw, confirm, invite)
                if error:
                    show_message(error)
                else:
                    show_message("Account created. Open the Login tab and sign in.", "ok")
    st.html(FOOTER_HTML)


def render_dhan_page():
    st.html(AUTH_CSS)
    _, middle, _ = st.columns([1, 1.25, 1])
    with middle:
        st.html(welcome_card("STEP 2 OF 2", "Connect your Dhan account", "Remembered for your login once saved."))
        saved_cid, saved_tok, saved_proxy = load_saved_dhan_creds(st.session_state.get("lq_user", ""))
        with st.form("lq_dhan_form"):
            client_id = st.text_input("Dhan Client ID", value=saved_cid, type="password", placeholder="Enter your Dhan Client ID", autocomplete="off").strip()
            access_token = st.text_input("Dhan Access Token", value=saved_tok, type="password", placeholder="Paste your Access Token", autocomplete="off").strip()
            remember_dhan = st.checkbox("Remember Client ID & Access Token after login", value=True)
            connect = st.form_submit_button("CONNECT DHAN", width="stretch")
        if connect:
            with st.spinner("Checking with Dhan..."):
                error = verify_dhan(client_id, access_token)
            if error:
                show_message(error)
            else:
                st.session_state["dhan_client_id"] = client_id
                st.session_state["dhan_access_token"] = access_token
                st.session_state["trueip_proxy_url"] = saved_proxy
                if remember_dhan:
                    save_dhan_creds(st.session_state["lq_user"], client_id, access_token, saved_proxy)
                st.rerun()
        st.button("Logout", key="lq_logout", on_click=logout)
    st.html(FOOTER_HTML)


def login_gate():
    if "lq_user" not in st.session_state:
        restore_session()
    if "lq_user" not in st.session_state:
        render_login_page()
        sync_cookie()
        st.stop()
    hydrate_user_dhan(st.session_state["lq_user"])
    if "dhan_access_token" not in st.session_state or "dhan_client_id" not in st.session_state:
        render_dhan_page()
        sync_cookie()
        st.stop()


login_gate()

# =============================================================================
# 0. TERMINAL THEME
# =============================================================================
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&display=swap');
    :root { --bg-primary: #F8FAFC; --card-bg: #FFFFFF; --border-subtle: rgba(148, 163, 184, 0.25); --text-primary: #0F172A; }
    html, body, [class*="css"] { font-family: 'Inter', sans-serif; background-color: var(--bg-primary); color: var(--text-primary); }
    .stApp { background: #F8FAFC; }
    #MainMenu, footer, .stDeployButton, [data-testid="stDeployButton"], [data-testid="stAppDeployButton"], [data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stDecoration"] { visibility: hidden !important; display: none !important; }
    header[data-testid="stHeader"] { background: transparent !important; border-bottom: none !important; height: 1.6rem !important; }
    .block-container { padding-top: 0.75rem; padding-bottom: 2rem; max-width: 100%; }

    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #051636 0%, #072052 55%, #04122B 100%) !important;
        border-right: 1px solid rgba(56, 189, 248, 0.22);
        box-shadow: 4px 0 24px rgba(2, 12, 34, 0.14);
        color: #F8FAFC;
    }
    section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
        padding-top: 0.65rem; padding-left: 0.85rem; padding-right: 0.85rem;
    }
    section[data-testid="stSidebar"] label p, section[data-testid="stSidebar"] p, section[data-testid="stSidebar"] span {
        color: #F1F5F9;
    }
    .lq-sb-brand {
        display: flex; align-items: center; gap: 11px;
        padding: 10px 12px 14px 12px;
        border-bottom: 1px solid rgba(148, 163, 184, 0.18); margin-bottom: 12px;
    }
    .lq-sb-logo-box {
        width: 38px; height: 38px; border-radius: 11px;
        background: linear-gradient(135deg, rgba(250, 204, 21, 0.24), rgba(37, 99, 235, 0.28));
        border: 1px solid rgba(250, 204, 21, 0.45);
        display: flex; align-items: center; justify-content: center; flex-shrink: 0;
    }
    .lq-sb-title {
        font-size: 1.16rem; font-weight: 800; font-style: italic;
        letter-spacing: 0.03em; color: #FFFFFF; line-height: 1.05;
    }
    .lq-sb-sub {
        font-size: 0.62rem; font-weight: 700; letter-spacing: 0.16em;
        color: #FDE047; text-transform: uppercase; margin-top: 4px;
    }
    .lq-sb-sec {
        display: flex; align-items: center; justify-content: space-between;
        font-size: 0.72rem; font-weight: 800; letter-spacing: 0.09em;
        text-transform: uppercase; color: #93C5FD; margin: 14px 4px 8px 4px;
    }
    .st-key-lq_nav_radio [data-testid="stRadio"] > div { gap: 4px; }
    .st-key-lq_nav_radio [data-testid="stRadio"] label > div:first-child { display: none !important; }
    .st-key-lq_nav_radio [data-testid="stRadio"] label {
        padding: 10px 14px !important; border-radius: 11px !important; cursor: pointer;
        transition: all 0.15s ease; margin: 0 !important; background: transparent; border: 1px solid transparent;
    }
    .st-key-lq_nav_radio [data-testid="stRadio"] label:hover {
        background: rgba(255, 255, 255, 0.07); border-color: rgba(148, 163, 184, 0.16);
    }
    .st-key-lq_nav_radio [data-testid="stRadio"] label[data-checked="true"],
    .st-key-lq_nav_radio [data-testid="stRadio"] label:has(input:checked) {
        background: linear-gradient(90deg, #0EA5E9 0%, #2563EB 100%) !important;
        border-color: rgba(125, 211, 252, 0.45) !important;
        box-shadow: 0 6px 16px rgba(37, 99, 235, 0.32);
    }
    .st-key-lq_nav_radio [data-testid="stRadio"] label p { color: #FFFFFF !important; font-weight: 700; font-size: 0.92rem; }
    section[data-testid="stSidebar"] [data-testid="stSelectbox"] div[data-baseweb="select"] > div,
    section[data-testid="stSidebar"] [data-testid="stNumberInput"] input,
    section[data-testid="stSidebar"] [data-testid="stTextInput"] input {
        background-color: #0B214A !important; color: #F8FAFC !important; -webkit-text-fill-color: #F8FAFC !important;
        border: 1px solid rgba(148, 163, 184, 0.28) !important; border-radius: 9px !important; font-size: 0.86rem;
    }
    section[data-testid="stSidebar"] [data-testid="stSelectbox"] span { color: #F8FAFC !important; }
    section[data-testid="stSidebar"] [data-testid="stDateInput"] > div > div,
    section[data-testid="stSidebar"] [data-testid="stDateInput"] div[data-baseweb="input"],
    section[data-testid="stSidebar"] [data-testid="stDateInput"] input {
        background-color: #FFFFFF !important; color: #0F172A !important; -webkit-text-fill-color: #0F172A !important;
        font-weight: 700 !important; opacity: 1 !important; border-radius: 9px !important;
    }
    section[data-testid="stSidebar"] [data-testid="stDateInput"] span,
    section[data-testid="stSidebar"] [data-testid="stDateInput"] div[data-baseweb="input"] span {
        color: #0F172A !important; -webkit-text-fill-color: #0F172A !important; opacity: 1 !important;
    }
    section[data-testid="stSidebar"] [data-testid="stExpander"] {
        background: rgba(255, 255, 255, 0.03); border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 12px; margin-top: 8px; overflow: hidden;
    }
    section[data-testid="stSidebar"] [data-testid="stExpander"] summary p { font-weight: 700; font-size: 0.86rem; color: #F8FAFC; }
    section[data-testid="stSidebar"] .stButton button {
        border-radius: 10px !important; border: 1px solid rgba(148, 163, 184, 0.25) !important;
        background: rgba(255, 255, 255, 0.06) !important; color: #F8FAFC !important; font-weight: 600 !important;
    }
    .st-key-lq_run_scanner button {
        width: 100%; border-radius: 11px !important; min-height: 42px !important;
        border: 1px solid rgba(125, 211, 252, 0.45) !important;
        background: linear-gradient(90deg, #0EA5E9 0%, #2563EB 100%) !important;
        box-shadow: 0 6px 16px rgba(37, 99, 235, 0.30); margin-top: 6px;
    }
    .st-key-lq_run_scanner button p { color: #FFFFFF !important; font-weight: 700 !important; font-size: 0.9rem !important; }
    .lq-sb-wave {
        margin-top: 14px; border-radius: 12px; overflow: hidden;
        background: radial-gradient(circle at 50% 80%, rgba(250, 204, 21, 0.22), rgba(3, 17, 43, 0.96));
        border: 1px solid rgba(250, 204, 21, 0.24);
    }
    .lq-sb-ver { text-align: center; font-size: 0.74rem; font-weight: 600; color: #94A3B8; padding: 8px 6px 2px 6px; }

    .lq-header { background: #FFFFFF; border: 1px solid var(--border-subtle); border-radius: 16px; padding: 12px 18px; margin-bottom: 10px;
        display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04); }
    .lq-title { font-size: 1.5rem; font-weight: 800; color: #0B1F4B; margin: 0; line-height: 1.15; }
    .lq-subtitle { font-size: 0.68rem; font-weight: 700; letter-spacing: 0.14em; color: #B45309; text-transform: uppercase; margin: 2px 0 0 0; }
    .lq-badges-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
    .lq-pill { display: inline-flex; align-items: center; gap: 6px; padding: 6px 13px; border-radius: 999px; font-size: 0.74rem; font-weight: 700;
        font-family: 'JetBrains Mono', monospace; background: #F1F5F9; border: 1px solid #CBD5E1; color: #1E293B; }
    .lq-pill.green { border-color: #86EFAC; color: #065F46; background: #ECFDF5; }
    .lq-pill.red   { border-color: #FCA5A5; color: #991B1B; background: #FEF2F2; }
    .lq-pill.blue  { border-color: #93C5FD; color: #1E40AF; background: #EFF6FF; }
    .lq-pill.yellow{ border-color: #FCD34D; color: #92400E; background: #FFFBEB; }
    .lq-pill.pink  { border-color: #FDA4AF; color: #9F1239; background: #FFF1F2; }
    .lq-subbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 12px; }

    .mode-card { border-radius: 14px; padding: 11px 16px; border: 1px solid #CBD5E1; background: #F8FAFC; margin-bottom: 6px; color: #0F172A; font-size: 0.88rem; }
    .mode-card.paper-active { border-color: #7DD3FC; background: #F0F9FF; }
    .mode-card.real-active  { border-color: #6EE7B7; background: #ECFDF5; }

    .lq-log-shell { background: #FFFFFF; border: 1px solid var(--border-subtle); border-radius: 16px; padding: 16px 18px;
        box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04); margin-bottom: 14px; }
    .lq-log-top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 12px; }
    .lq-log-title { font-size: 1.0rem; font-weight: 800; letter-spacing: 0.03em; color: #0F172A; text-transform: uppercase; }
    .lq-log-meta { font-size: 0.74rem; color: #475569; font-family: 'JetBrains Mono', monospace; }
    .lq-timing-list { background: #F8FAFC; border: 1px solid #CBD5E1; border-radius: 12px; padding: 10px 14px; margin-bottom: 12px;
        font-family: 'JetBrains Mono', monospace; font-size: 0.78rem; color: #0F172A; }
    .lq-timing-item { padding: 4px 0; border-bottom: 1px dashed #E2E8F0; }
    .lq-timing-item:last-child { border-bottom: none; }
    .lq-table-wrap { overflow-x: auto; border-radius: 12px; border: 1px solid #CBD5E1; background: #FFFFFF; margin-bottom: 8px; }
    table.lq-table { width: 100%; border-collapse: collapse; font-size: 0.82rem; font-family: 'JetBrains Mono', monospace; }
    table.lq-table thead tr { background: linear-gradient(90deg, #1E3A8A 0%, #2563EB 100%); }
    table.lq-table th { padding: 10px 12px; text-align: left; color: #FFFFFF; font-family: 'Inter', sans-serif; font-size: 0.72rem; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase; }
    table.lq-table td { padding: 10px 12px; border-bottom: 1px solid #E2E8F0; color: #0F172A; white-space: nowrap; }
    table.lq-table tbody tr.row-target { background: #ECFDF5; }
    table.lq-table tbody tr.row-sl { background: #FEF2F2; }
    table.lq-table tbody tr.row-open { background: #FFFBEB; }
    .chip { display: inline-block; padding: 3px 9px; border-radius: 6px; font-size: 0.71rem; font-weight: 800; }
    .chip-ce { background: #DCFCE7; color: #047857; border: 1px solid #86EFAC; }
    .chip-pe { background: #FEE2E2; color: #B91C1C; border: 1px solid #FCA5A5; }
    .chip-target { background: #DCFCE7; color: #047857; border: 1px solid #6EE7B7; }
    .chip-sl { background: #FEE2E2; color: #B91C1C; border: 1px solid #FCA5A5; }
    .chip-open { background: #FEF3C7; color: #B45309; border: 1px solid #FCD34D; }
    .pnl-pos { color: #047857; font-weight: 800; } .pnl-neg { color: #DC2626; font-weight: 800; } .pnl-neu { color: #64748B; }
    </style>
    """,
    unsafe_allow_html=True,
)

# =============================================================================
# 1. PINE YELLOW CANDLE STRATEGY ENGINE (Fixed ₹15,000 Target + Daily Loss Cap)
# =============================================================================
EPS = 1e-9


class Candle(NamedTuple):
    time: datetime
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class Rules:
    lot_size: int = 65
    risk_per_trade: float = 2500.0
    max_entry_amount: float = DEFAULT_MAX_ENTRY_AMOUNT
    target_amount: float = DEFAULT_TARGET_AMOUNT
    max_profit_amount: float = DEFAULT_MAX_PROFIT_AMOUNT
    max_daily_loss: float = DEFAULT_MAX_DAILY_LOSS
    price_min: float = 125.0
    price_max: float = 150.0
    max_yellow_range_pct: float = 10.0
    max_sl_pct: float = 15.0
    require_green: bool = False
    max_wait_candles: int = 12
    cooldown_candles: int = 5
    max_ce_per_day: int = MAX_CE_PER_DAY
    max_pe_per_day: int = MAX_PE_PER_DAY
    max_trades_per_day: int = MAX_TRADES_PER_DAY
    use_trailing_profit_lock: bool = False
    trail_trigger_profit: float = DEFAULT_TRAIL_TRIGGER_PROFIT
    trail_lock_profit: float = DEFAULT_TRAIL_LOCK_PROFIT
    use_touch_fall_fast_sl: bool = True
    fast_sl_profit_gate: float = DEFAULT_FAST_SL_PROFIT_GATE
    fast_sl_max_loss: float = DEFAULT_FAST_SL_MAX_LOSS
    max_sl_pts_100_to_200: float = 15.0
    max_sl_pts_200_to_400: float = 20.0
    skip_entry_above_400: bool = True
    mintick: float = 0.05


def get_max_profit_cap(rules: Rules) -> float:
    return round(float(getattr(rules, "max_profit_amount", DEFAULT_MAX_PROFIT_AMOUNT)), 2)


def _cap_profit_val(val: float, max_profit: float) -> float:
    if val > max_profit:
        return round(max_profit, 2)
    return round(val, 2)


@dataclass
class YellowSetup:
    candle_index: int
    candle_time: datetime
    high: float
    low: float
    range_pts: float
    range_pct: float
    wick_side: str


@dataclass
class Trade:
    strike: str
    side: str
    mode: str
    yellow_time: datetime
    entry_time: datetime
    entry: float
    stop: float
    target: float
    lots: int
    qty: int
    entry_no: int = 1
    total_entries_in_day: int = 1
    level_touches_in_day: int = 1
    highest_hit_r: int = 0
    actual_sl_risk: float = 0.0
    purchase_value: float = 0.0
    max_profit_cap: float = DEFAULT_MAX_PROFIT_AMOUNT
    status: str = "OPEN"
    exit_price: float | None = None
    exit_time: datetime | None = None
    max_high: float = 0.0
    max_booked_profit: float = 0.0
    highest_r_label: str = "-"
    pnl: float = 0.0
    trail_locked: bool = False

    @property
    def booked_label(self) -> str:
        if self.status in ("TARGET HIT", "TRAIL LOCK HIT") or self.max_booked_profit > EPS:
            return "TARGET BOOKED"
        if self.status in ("SL HIT", "FAST SL HIT") or self.pnl < -EPS:
            return "SL HIT"
        return "OPEN"

    @property
    def booked_profit_amount(self) -> float:
        if self.booked_label == "TARGET BOOKED":
            return round(min(self.max_profit_cap, max(0.0, self.max_booked_profit)), 2)
        return 0.0

    @property
    def exit_level_str(self) -> str:
        if self.exit_price is not None and self.exit_price > 0:
            return f"₹{self.exit_price:,.2f}"
        return "-"

    def full_entry_row(self, live_ltp: float | None = None) -> dict:
        display_pnl = self.pnl
        if self.status in ("OPEN", "OPEN AT EOD") and live_ltp is not None and live_ltp > 0:
            raw_live = (live_ltp - self.entry) * self.qty
            capped_live = _cap_profit_val(min(self.max_profit_cap, raw_live), self.max_profit_cap)
            if self.trail_locked:
                display_pnl = _cap_profit_val(max(self.max_booked_profit, capped_live), self.max_profit_cap)
            else:
                display_pnl = capped_live
        if display_pnl > self.max_profit_cap:
            display_pnl = round(self.max_profit_cap, 2)
        r_tag = f" ({self.highest_hit_r}R)" if self.highest_hit_r >= 2 else ""
        entry_time_str = f"{self.entry_time:%H:%M}" if self.entry_no > 0 else "-"
        exit_time_str = f"{self.exit_time:%H:%M}" if (self.entry_no > 0 and self.exit_time is not None) else "-"
        return {
            "Strike": self.strike,
            "Side": self.side,
            "YC Time": f"{self.yellow_time:%H:%M}",
            "Entry Time": entry_time_str,
            "Exit Time": exit_time_str,
            "Entry": round(self.entry, 2),
            "SL": round(self.stop, 2),
            "Target": round(self.target, 2),
            "Touches": self.level_touches_in_day,
            "Entries": f"#{self.entry_no}/{self.total_entries_in_day}",
            "Exit": self.exit_level_str,
            "Peak": round(max(self.entry, self.max_high), 2),
            "Lots": self.lots,
            "Qty": self.qty,
            "Booked / SL": f"{self.booked_label}{r_tag}",
            "Booked Profit": self.booked_profit_amount,
            "P&L": round(display_pnl, 2),
        }


def _to_ticks(val: float, mintick: float) -> int:
    return int(round(val / max(1e-6, mintick)))


def evaluate_yellow_candle(c: Candle, rules: Rules, candle_index: int = 0) -> YellowSetup | None:
    mt = max(0.05, float(rules.mintick or 0.05))
    o_t = _to_ticks(c.open, mt)
    h_t = _to_ticks(c.high, mt)
    l_t = _to_ticks(c.low, mt)
    c_t = _to_ticks(c.close, mt)

    if h_t <= l_t or c.high <= 0.0:
        return None

    has_upper_wick = h_t > max(o_t, c_t)
    has_lower_wick = l_t < min(o_t, c_t)

    if has_upper_wick and has_lower_wick:
        return None

    range_pct = ((c.high - c.low) / c.high) * 100.0
    if range_pct > rules.max_yellow_range_pct + EPS:
        return None

    if has_lower_wick and not has_upper_wick:
        wick_side = "LOWER WICK"
    elif has_upper_wick and not has_lower_wick:
        wick_side = "UPPER WICK"
    else:
        wick_side = "WICKLESS"

    return YellowSetup(
        candle_index=candle_index,
        candle_time=c.time,
        high=round(c.high, 2),
        low=round(c.low, 2),
        range_pts=round(c.high - c.low, 2),
        range_pct=round(range_pct, 2),
        wick_side=wick_side,
    )


def compute_pine_yc_sizing(
    entry_price: float,
    sl_price: float,
    risk_budget: float,
    lot_size: int,
    max_entry_amount: float = DEFAULT_MAX_ENTRY_AMOUNT,
    target_amount: float = DEFAULT_TARGET_AMOUNT,
    mintick: float = 0.05,
) -> tuple[int, int, float, float, float]:
    unit = max(1, int(lot_size))
    risk_pts = max(mintick, round(entry_price - sl_price, 2))
    risk_per_lot = max(EPS, risk_pts * unit)
    lots = max(1, int((max(0.0, risk_budget) / risk_per_lot) + 0.5))

    if max_entry_amount > 0 and entry_price > 0:
        cost_per_lot = entry_price * unit
        if cost_per_lot <= max_entry_amount + EPS:
            max_lots_by_capital = max(1, int(max_entry_amount // cost_per_lot))
            lots = min(lots, max_lots_by_capital)

    qty = lots * unit
    actual_sl_risk = round(qty * risk_pts, 2)
    purchase_value = round(qty * entry_price, 2)
    fixed_target_price = round(entry_price + (max(0.0, target_amount) / max(1, qty)), 2)
    return lots, qty, actual_sl_risk, purchase_value, fixed_target_price


def find_first_yellow_in_range(candles: list[Candle], rules: Rules) -> YellowSetup | None:
    if len(candles) < 2:
        return None
    for idx in range(len(candles) - 1):
        c = candles[idx]
        yc = evaluate_yellow_candle(c, rules, candle_index=idx)
        if yc is None:
            continue
        entry_price = round(yc.high, 2)
        sl_price = round(yc.low, 2)
        if (entry_price - sl_price) <= EPS:
            continue
        if not (rules.price_min - EPS <= entry_price <= rules.price_max + EPS):
            continue
        return yc
    return None


def run_strike(
    candles: list[Candle],
    prev_day: tuple | None,
    rules: Rules,
    strike: str = "",
    side: str = "",
    unfinished_from: datetime | None = None,
    fixed_setup: YellowSetup | None = None,
) -> list[Trade]:
    if not candles:
        return []

    yc = fixed_setup if fixed_setup is not None else find_first_yellow_in_range(candles, rules)
    if yc is None:
        return []

    yc_idx = yc.candle_index
    entry_price = round(yc.high, 2)
    sl_price = round(yc.low, 2)
    risk_pts = round(entry_price - sl_price, 2)
    if risk_pts <= EPS:
        return []

    max_profit_cap = get_max_profit_cap(rules)
    effective_target_amt = round(min(float(getattr(rules, "target_amount", DEFAULT_TARGET_AMOUNT)), max_profit_cap), 2)

    lots, qty, actual_sl_risk, purchase_value, fixed_target_price = compute_pine_yc_sizing(
        entry_price=entry_price,
        sl_price=sl_price,
        risk_budget=rules.risk_per_trade,
        lot_size=rules.lot_size,
        max_entry_amount=float(getattr(rules, "max_entry_amount", DEFAULT_MAX_ENTRY_AMOUNT)),
        target_amount=effective_target_amt,
        mintick=rules.mintick,
    )

    fixed_target_amt = round(min(effective_target_amt, (fixed_target_price - entry_price) * qty), 2)
    trail_enabled = bool(getattr(rules, "use_trailing_profit_lock", False))
    trail_trigger_amt = float(getattr(rules, "trail_trigger_profit", DEFAULT_TRAIL_TRIGGER_PROFIT))
    trail_lock_amt = min(max_profit_cap, float(getattr(rules, "trail_lock_profit", DEFAULT_TRAIL_LOCK_PROFIT)))
    trail_sl_price = round(entry_price + (trail_lock_amt / max(1, qty)), 2)

    eval_bars = [
        b for b in candles[yc_idx + 1:]
        if unfinished_from is None or b.time < unfinished_from
    ]

    touches_count = sum(
        1 for b in eval_bars
        if b.low <= entry_price + EPS and b.high >= entry_price - EPS
    )

    trades: list[Trade] = []
    trade_open = False
    armed = True
    bars_since_exit = 999999
    current_trade: Trade | None = None
    active_sl = sl_price

    for bar in eval_bars:
        entered_on_this_bar = False
        if not trade_open:
            bars_since_exit += 1
            if not armed and bars_since_exit >= max(1, int(rules.cooldown_candles)) and bar.low < entry_price - EPS:
                armed = True

            green_ok = (not rules.require_green) or (bar.close > bar.open + EPS)
            if armed and green_ok and bar.high > entry_price + EPS:
                trade_open = True
                entered_on_this_bar = True
                armed = False
                active_sl = sl_price
                current_trade = Trade(
                    strike=strike,
                    side=side,
                    mode=yc.wick_side,
                    yellow_time=yc.candle_time,
                    entry_time=bar.time,
                    entry=entry_price,
                    stop=active_sl,
                    target=fixed_target_price,
                    lots=lots,
                    qty=qty,
                    entry_no=len(trades) + 1,
                    level_touches_in_day=max(1, touches_count),
                    actual_sl_risk=actual_sl_risk,
                    purchase_value=purchase_value,
                    max_profit_cap=max_profit_cap,
                    max_high=round(bar.high, 2),
                    status="OPEN",
                    pnl=_cap_profit_val(min(fixed_target_amt, (bar.close - entry_price) * qty), max_profit_cap),
                )
                trades.append(current_trade)

        if trade_open and current_trade is not None and not entered_on_this_bar:
            if bar.high > current_trade.max_high:
                current_trade.max_high = round(bar.high, 2)

            bar_peak_profit = (bar.high - entry_price) * qty
            if trail_enabled and (not current_trade.trail_locked) and bar_peak_profit >= trail_trigger_amt - EPS:
                current_trade.trail_locked = True
                active_sl = trail_sl_price
                current_trade.stop = active_sl
                current_trade.max_booked_profit = _cap_profit_val(max(current_trade.max_booked_profit, trail_lock_amt), max_profit_cap)

            if bar.high >= fixed_target_price - EPS:
                booked_cap = _cap_profit_val(
                    min(fixed_target_amt, max(trail_lock_amt if current_trade.trail_locked else 0.0, (fixed_target_price - entry_price) * qty)),
                    max_profit_cap,
                )
                current_trade.exit_time = bar.time
                current_trade.exit_price = fixed_target_price
                current_trade.max_booked_profit = _cap_profit_val(max(current_trade.max_booked_profit, booked_cap), max_profit_cap)
                current_trade.pnl = current_trade.max_booked_profit
                current_trade.status = "TARGET HIT"
                current_trade.highest_r_label = "TARGET"
                trade_open = False
                armed = False
                bars_since_exit = 0
                current_trade = None

            elif bar.low <= active_sl + EPS:
                current_trade.exit_time = bar.time
                current_trade.exit_price = round(active_sl, 2)
                if trail_enabled and current_trade.trail_locked:
                    locked_prof = _cap_profit_val(trail_lock_amt, max_profit_cap)
                    current_trade.max_booked_profit = _cap_profit_val(max(current_trade.max_booked_profit, locked_prof), max_profit_cap)
                    current_trade.pnl = locked_prof
                    current_trade.status = "TRAIL LOCK HIT"
                else:
                    current_trade.status = "SL HIT"
                    current_trade.pnl = round(-actual_sl_risk, 2)
                trade_open = False
                armed = False
                bars_since_exit = 0
                current_trade = None
            else:
                raw_pnl = (bar.close - entry_price) * qty
                capped_pnl = _cap_profit_val(min(fixed_target_amt, raw_pnl), max_profit_cap)
                if trail_enabled and current_trade.trail_locked:
                    current_trade.pnl = _cap_profit_val(max(trail_lock_amt, capped_pnl), max_profit_cap)
                else:
                    current_trade.pnl = capped_pnl

    if trade_open and current_trade is not None and eval_bars:
        last_bar = eval_bars[-1]
        current_trade.exit_time = last_bar.time
        current_trade.exit_price = round(last_bar.close, 2)
        raw_pnl = (last_bar.close - entry_price) * qty
        capped_pnl = _cap_profit_val(min(fixed_target_amt, raw_pnl), max_profit_cap)
        if trail_enabled and current_trade.trail_locked:
            locked_prof = _cap_profit_val(max(trail_lock_amt, capped_pnl), max_profit_cap)
            current_trade.max_booked_profit = _cap_profit_val(max(current_trade.max_booked_profit, trail_lock_amt), max_profit_cap)
            current_trade.pnl = locked_prof
            current_trade.status = "TRAIL LOCK HIT"
        else:
            current_trade.pnl = capped_pnl
            current_trade.status = (
                "OPEN AT EOD"
                if (last_bar.time.hour >= 15 and last_bar.time.minute >= 25)
                else "OPEN"
            )

    total_entries = len(trades)
    for t in trades:
        t.total_entries_in_day = total_entries
    return trades


def _apply_daily_loss_guardrail(trades: list[Trade], max_daily_loss: float) -> list[Trade]:
    if max_daily_loss <= 0:
        return trades
    loss_limit = -abs(float(max_daily_loss))
    running_pnl = 0.0
    filtered: list[Trade] = []
    for t in trades:
        if t.entry_no <= 0:
            filtered.append(t)
            continue
        if running_pnl <= loss_limit + EPS:
            continue
        filtered.append(t)
        running_pnl += float(t.pnl or 0.0)
    return filtered


def scan_day(strikes: dict, rules: Rules) -> list[Trade]:
    best_ce: list[Trade] = []
    best_ce_key: tuple | None = None
    fallback_ce: list[Trade] = []
    fallback_ce_key: tuple | None = None

    best_pe: list[Trade] = []
    best_pe_key: tuple | None = None
    fallback_pe: list[Trade] = []
    fallback_pe_key: tuple | None = None

    for label, (side, prev_day, candles, unfinished_from) in strikes.items():
        if prev_day is None or not candles:
            continue
        yc = find_first_yellow_in_range(candles, rules)
        if yc is None:
            continue
        found = run_strike(
            candles=candles,
            prev_day=prev_day,
            rules=rules,
            strike=label,
            side=side,
            unfinished_from=unfinished_from,
            fixed_setup=yc,
        )
        setup_key = (yc.candle_time, label)
        if side == "CE":
            if found:
                entry_key = (found[0].entry_time, yc.candle_time, label)
                if best_ce_key is None or entry_key < best_ce_key:
                    best_ce_key = entry_key
                    best_ce = found
            elif fallback_ce_key is None or setup_key < fallback_ce_key:
                fallback_ce_key = setup_key
                fallback_ce = [
                    Trade(
                        strike=label,
                        side="CE",
                        mode=yc.wick_side,
                        yellow_time=yc.candle_time,
                        entry_time=yc.candle_time,
                        entry=yc.high,
                        stop=yc.low,
                        target=round(yc.high + 2.0 * max(rules.mintick, yc.high - yc.low), 2),
                        lots=0,
                        qty=0,
                        entry_no=0,
                        total_entries_in_day=0,
                        level_touches_in_day=0,
                        status="WAITING",
                        pnl=0.0,
                    )
                ]
        elif side == "PE":
            if found:
                entry_key = (found[0].entry_time, yc.candle_time, label)
                if best_pe_key is None or entry_key < best_pe_key:
                    best_pe_key = entry_key
                    best_pe = found
            elif fallback_pe_key is None or setup_key < fallback_pe_key:
                fallback_pe_key = setup_key
                fallback_pe = [
                    Trade(
                        strike=label,
                        side="PE",
                        mode=yc.wick_side,
                        yellow_time=yc.candle_time,
                        entry_time=yc.candle_time,
                        entry=yc.high,
                        stop=yc.low,
                        target=round(yc.high + 2.0 * max(rules.mintick, yc.high - yc.low), 2),
                        lots=0,
                        qty=0,
                        entry_no=0,
                        total_entries_in_day=0,
                        level_touches_in_day=0,
                        status="WAITING",
                        pnl=0.0,
                    )
                ]

    chosen_ce = best_ce if best_ce else fallback_ce
    chosen_pe = best_pe if best_pe else fallback_pe
    combined = _apply_daily_loss_guardrail(chosen_ce + chosen_pe, float(getattr(rules, "max_daily_loss", DEFAULT_MAX_DAILY_LOSS)))
    return combined


# =============================================================================
# 2. DHAN DATA + FAST PARALLEL LOADER + REAL ORDER EXECUTION
# =============================================================================
SCRIP_URL = "https://images.dhan.co/api-data/api-scrip-master.csv"
MARKET_OPEN, MARKET_CLOSE = dtime(9, 15), dtime(15, 30)
INDEXES = {
    "NIFTY": {"id": "13", "exchange": "NSE", "segment": "NSE_FNO", "step": 50},
    "SENSEX": {"id": "51", "exchange": "BSE", "segment": "BSE_FNO", "step": 100},
}


@st.cache_data(ttl=3600, show_spinner=False)
def load_contracts(index: str) -> pd.DataFrame:
    response = requests.get(SCRIP_URL, timeout=60)
    response.raise_for_status()
    wanted = ["SEM_EXM_EXCH_ID", "SEM_SMST_SECURITY_ID", "SEM_INSTRUMENT_NAME", "SEM_TRADING_SYMBOL",
              "SEM_CUSTOM_SYMBOL", "SEM_LOT_UNITS", "SEM_EXPIRY_DATE", "SEM_STRIKE_PRICE", "SEM_OPTION_TYPE"]
    df = pd.read_csv(io.BytesIO(response.content), usecols=wanted, low_memory=False)
    df = df[(df["SEM_EXM_EXCH_ID"] == INDEXES[index]["exchange"])
            & (df["SEM_INSTRUMENT_NAME"] == "OPTIDX")
            & (df["SEM_TRADING_SYMBOL"].astype(str).str.startswith(f"{index}-")
               | df["SEM_CUSTOM_SYMBOL"].astype(str).str.startswith(f"{index} "))]
    return pd.DataFrame({
        "id": df["SEM_SMST_SECURITY_ID"].astype(int),
        "expiry": pd.to_datetime(df["SEM_EXPIRY_DATE"]).dt.date,
        "strike": df["SEM_STRIKE_PRICE"].astype(float),
        "side": df["SEM_OPTION_TYPE"].astype(str),
        "lot": df["SEM_LOT_UNITS"].astype(float).astype(int),
    }).reset_index(drop=True)


def expiries_from(contracts: pd.DataFrame, day: date) -> list:
    return sorted(e for e in contracts["expiry"].unique() if e >= day)[:8]


def default_expiry(expiries: list, day: date) -> date:
    return next((e for e in expiries if e > day), expiries[0])


def dhan_error(res) -> str:
    remarks = res.get("remarks") if isinstance(res, dict) else res
    if isinstance(remarks, dict):
        remarks = " ".join(str(v) for v in remarks.values() if v)
    return str(remarks or "Dhan gave no reason")


def is_token_error_text(msg: str) -> bool:
    u = (msg or "").upper()
    return any(k in u for k in ("DH-901", "807", "TOKEN EXPIRED", "INVALID TOKEN", "AUTHENTICATION FAILED"))


def parse_candles(data, last: date) -> list[Candle]:
    if not data or not data.get("timestamp"):
        return []
    out = []
    for stamp, o, h, low, c in zip(data["timestamp"], data["open"], data["high"], data["low"], data["close"]):
        when = datetime.fromtimestamp(float(stamp), IST).replace(tzinfo=None)
        if when.date() <= last and MARKET_OPEN <= when.time() < MARKET_CLOSE:
            out.append(Candle(when, float(o), float(h), float(low), float(c)))
    return sorted(out)


def _post_dhan_order(url: str, payload: dict, token: str, proxy_url: str) -> dict:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "access-token": token,
    }
    proxies = {"http": proxy_url, "https": proxy_url}
    resp = requests.post(url, json=payload, headers=headers, proxies=proxies, timeout=12)
    try:
        data = resp.json()
    except Exception:
        data = {"status": "error", "http_status": resp.status_code, "remarks": resp.text}
    if isinstance(data, dict) and resp.status_code >= 400 and "remarks" not in data:
        data["remarks"] = f"HTTP {resp.status_code}: {resp.text}"
    return data


def place_real_buy(
    client_id: str,
    token: str,
    security_id: int,
    segment: str,
    qty: int,
    entry_price: float,
    sl_price: float,
    target_price: float,
    proxy_url: str,
    use_super_order: bool = True,
    correlation_id: str = "",
) -> dict:
    if not proxy_url:
        raise RuntimeError("TrueIP Proxy URL is empty.")

    cid = correlation_id[:30] if correlation_id else f"YC{int(time.time() * 1000)}"

    if use_super_order:
        url = "https://api.dhan.co/v2/super/orders"
        payload = {
            "dhanClientId": str(client_id),
            "correlationId": cid,
            "transactionType": "BUY",
            "exchangeSegment": segment,
            "productType": "INTRADAY",
            "orderType": "MARKET",
            "validity": "DAY",
            "securityId": str(security_id),
            "quantity": int(qty),
            "price": 0.0,
            "targetPrice": round(float(target_price), 2),
            "stopLossPrice": round(float(sl_price), 2),
            "trailingJump": 0.0,
        }
        res = _post_dhan_order(url, payload, token, proxy_url)
        if isinstance(res, dict) and (res.get("orderId") or res.get("status") == "success"):
            return res

    std_url = "https://api.dhan.co/v2/orders"
    std_payload = {
        "dhanClientId": str(client_id),
        "correlationId": cid,
        "transactionType": "BUY",
        "exchangeSegment": segment,
        "productType": "INTRADAY",
        "orderType": "MARKET",
        "validity": "DAY",
        "securityId": str(security_id),
        "quantity": int(qty),
        "price": 0.0,
    }
    return _post_dhan_order(std_url, std_payload, token, proxy_url)


@st.cache_resource
def request_clock(client_id: str) -> dict:
    return {"lock": threading.Lock(), "data": 0.0, "quote": 0.0}


class DhanData:
    GAP = {"data": 0.20, "quote": 1.0}

    def __init__(self, client_id: str, access_token: str):
        self.api = dhanhq(DhanContext(client_id, access_token))
        self._clock = request_clock(client_id)

    def _wait(self, kind: str):
        with self._clock["lock"]:
            start = max(time.monotonic(), self._clock[kind])
            self._clock[kind] = start + self.GAP[kind]
        time.sleep(max(0.0, start - time.monotonic()))

    def candles(self, security_id, segment: str, instrument: str, first: date, last: date) -> list[Candle]:
        error = ""
        for attempt in range(2):
            self._wait("data")
            res = self.api.intraday_minute_data(str(security_id), segment, instrument,
                                                first.isoformat(), (last + timedelta(days=1)).isoformat())
            if res.get("status") == "success":
                return parse_candles(res.get("data"), last)
            error = dhan_error(res)
            if any(code in error for code in ("DH-901", "DH-902", "807")):
                break
            if attempt < 1:
                time.sleep(0.4)
        raise RuntimeError(f"Dhan candle data failed: {error}")

    def prices(self, segment: str, ids: list) -> dict:
        self._wait("quote")
        res = self.api.ticker_data({segment: [int(i) for i in ids]})
        if res.get("status") != "success":
            raise RuntimeError(f"Dhan live price failed: {dhan_error(res)}")
        body = res.get("data") or {}
        quotes = (body.get("data", body) or {}).get(segment) or {}
        out: dict[int, float] = {}
        for k, v in quotes.items():
            if not isinstance(v, dict):
                continue
            raw_ltp = v.get("last_price") if v.get("last_price") is not None else v.get("LTP")
            if raw_ltp is not None:
                val = float(raw_ltp)
                if val > 0:
                    out[int(k)] = val
        return out


def merge(old, new: Candle) -> Candle:
    if old is None:
        return new
    return Candle(old.time, old.open, max(old.high, new.high), min(old.low, new.low), new.close)


def candle_start(when: datetime, minutes: int) -> datetime:
    since_open = when.hour * 60 + when.minute - (9 * 60 + 15)
    return when.replace(second=0, microsecond=0) - timedelta(minutes=since_open % minutes)


def group(bars: list[Candle], minutes: int) -> list[Candle]:
    out: list[Candle] = []
    for b in bars:
        start = candle_start(b.time, minutes)
        if out and out[-1].time == start:
            out[-1] = merge(out[-1], b)
        else:
            out.append(Candle(start, b.open, b.high, b.low, b.close))
    return out


def split_days(bars: list[Candle], day: date) -> tuple:
    today = [b for b in bars if b.time.date() == day]
    before = [b for b in bars if b.time.date() < day]
    if not before:
        return None, today, []
    prev_day_date = before[-1].time.date()
    previous = [b for b in before if b.time.date() == prev_day_date]
    return (max(b.high for b in previous), min(b.low for b in previous), previous[-1].close), today, previous


class DayFeed:
    def __init__(self, data: DhanData, index: str, day: date, each_side: int, expiry: date | None = None):
        self.data, self.index, self.day, self.each_side = data, index, day, each_side
        self.wanted_expiry = expiry
        self.segment = INDEXES[index]["segment"]
        self.expiry = self.lot_size = self.updated_at = None
        self.ids, self.sides, self.prev, self.prev_bars, self.minute = {}, {}, {}, {}, {}
        self.price, self.final_to = {}, {}
        self.failed, self.error, self.error_at = [], "", 0.0
        self.live = False
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._last_read = time.monotonic()
        self._range = (0.0, float("inf"))

    def _fetch_one_strike(self, row, since: date, asked: datetime):
        label = f"{int(row.strike)} {row.side}"
        bars = self.data.candles(row.id, self.segment, "OPTIDX", since, self.day)
        prev, today, prev_day_bars = split_days(bars, self.day)
        return label, int(row.id), row.side, prev, today, prev_day_bars, asked.replace(second=0, microsecond=0)

    def load(self, contracts: pd.DataFrame):
        info = INDEXES[self.index]
        since = self.day - timedelta(days=7)
        spot = [c for c in self.data.candles(info["id"], "IDX_I", "INDEX", since, self.day) if c.time.date() == self.day]
        if not spot:
            raise RuntimeError(f"No {self.index} candles for {self.day:%d %b %Y} yet. It may be a market holiday.")
        later = expiries_from(contracts, self.day)
        if not later:
            raise RuntimeError(f"No {self.index} option contracts found in Dhan's instrument list.")
        self.expiry = self.wanted_expiry if self.wanted_expiry in later else default_expiry(later, self.day)
        step = info["step"]
        atm = round(spot[0].open / step) * step
        near = contracts[(contracts["expiry"] == self.expiry) & (contracts["strike"] % step == 0)
                         & contracts["strike"].between(atm - self.each_side * step, atm + self.each_side * step)]
        if near.empty:
            raise RuntimeError(f"No {self.index} strikes near {atm} for expiry {self.expiry:%d %b %Y}.")
        self.lot_size = int(near["lot"].iloc[0])

        rows = list(near.sort_values(["strike", "side"]).itertuples())
        asked = now_ist()
        fatal_err = None
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(self._fetch_one_strike, r, since, asked): f"{int(r.strike)} {r.side}" for r in rows}
            for fut in as_completed(futures):
                label = futures[fut]
                try:
                    lbl, sid, side, prev, today, prev_day_bars, f_to = fut.result()
                    self.ids[lbl], self.sides[lbl], self.prev[lbl] = sid, side, prev
                    self.prev_bars[lbl] = prev_day_bars
                    self.minute[lbl] = {c.time: c for c in today}
                    self.final_to[lbl] = f_to
                    if today:
                        self.price[lbl] = today[-1].close
                except Exception as e:
                    err_txt = str(e)
                    if is_token_error_text(err_txt):
                        fatal_err = e
                    self.failed.append(f"{label}: {e}")

        if fatal_err is not None and not any(self.minute.values()):
            raise fatal_err
        if not any(self.minute.values()):
            raise RuntimeError("Dhan returned no option candles for this date.")
        self.updated_at = now_ist()

    def set_range(self, price_min: float, price_max: float, live: bool):
        self.live = live
        self._last_read = time.monotonic()
        self._range = (price_min, price_max)

    def stop(self):
        self._stop.set()

    def _distance(self, label: str) -> float:
        low, high = self._range
        price = self.price.get(label, 0.0)
        return max(low - price, price - high, 0.0)

    def _update_prices(self):
        with self._lock:
            sec_ids = list(self.ids.values())
        if not sec_ids:
            return
        prices = self.data.prices(self.segment, sec_ids)
        now = now_ist()
        minute = now.replace(second=0, microsecond=0)
        with self._lock:
            for label, security_id in self.ids.items():
                price = prices.get(int(security_id))
                if price is None:
                    continue
                self.price[label] = price
                if MARKET_OPEN <= minute.time() < MARKET_CLOSE:
                    self.minute[label][minute] = merge(
                        self.minute[label].get(minute),
                        Candle(minute, price, price, price, price),
                    )
            self.updated_at = now

    def _update_candles(self, label: str):
        minute = now_ist().replace(second=0, microsecond=0)
        official = self.data.candles(self.ids[label], self.segment, "OPTIDX", self.day, self.day)
        bars = {c.time: c for c in official if c.time.date() == self.day}
        with self._lock:
            for t, c in list(self.minute[label].items()):
                if t >= minute:
                    bars[t] = merge(bars.get(t), c)
                elif t >= minute - timedelta(minutes=1):
                    bars.setdefault(t, c)
            self.minute[label] = bars
            self.final_to[label] = minute

    def _settled_to(self, final_to: dict) -> datetime:
        newest = max(final_to.values())
        margin = self._range[1] * 0.25
        near = [t for label, t in final_to.items()
                if self._distance(label) <= margin and newest - t <= timedelta(minutes=2)]
        return min(near, default=newest)

    def day_view(self, timeframe: int) -> dict:
        self._last_read = time.monotonic()
        with self._lock:
            snapshot = {label: sorted(bars.values()) for label, bars in self.minute.items()}
            final_to = dict(self.final_to)
        settled = self._settled_to(final_to)
        view = {}
        for label, bars in snapshot.items():
            if self.prev[label] is None or not bars:
                continue
            unfinished = candle_start(min(settled, final_to[label]), timeframe) if self.live else None
            view[label] = (self.sides[label], self.prev[label], group(bars, timeframe), unfinished)
        return view


class LiveRefreshWorker:
    def __init__(
        self,
        feed: DayFeed,
        scan_fn: Callable,
        get_cfg: Callable[[], dict],
        client_id: str,
        access_token: str,
        scan_date: date,
    ):
        self.feed = feed
        self.scan_fn = scan_fn
        self._get_cfg_cb = get_cfg
        self.client_id = client_id
        self.access_token = access_token
        self.scan_date = scan_date
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.placed_real_keys: set[tuple[str, str, str]] = set()
        self.order_events: list[str] = []
        self._latest_cfg: dict | None = None
        self.snapshot: dict = {"trades": [], "view": {}, "prices": {}, "updated_at": None, "error": ""}

    def update_config(self, cfg: dict):
        with self._lock:
            self._latest_cfg = dict(cfg)

    def _safe_cfg(self) -> dict | None:
        with self._lock:
            if self._latest_cfg is not None:
                return dict(self._latest_cfg)
        try:
            return self._get_cfg_cb()
        except Exception:
            return None

    def start(self):
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._thread = threading.Thread(target=self._run, daemon=True)
                self._thread.start()

    def is_alive(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def stop(self):
        self._stop.set()

    def get_snapshot(self) -> dict:
        with self._lock:
            return {
                "trades": list(self.snapshot["trades"]),
                "view": dict(self.snapshot["view"]),
                "prices": dict(self.snapshot["prices"]),
                "updated_at": self.snapshot["updated_at"],
                "error": self.snapshot["error"],
                "order_events": list(self.order_events[-30:]),
            }

    def _is_market_live(self) -> bool:
        now = now_ist()
        return self.scan_date == now.date() and now.weekday() < 5 and MARKET_OPEN <= now.time() <= MARKET_CLOSE

    def _run(self):
        queue: list[str] = []
        done_minute = None
        next_quote = 0.0
        while not self._stop.is_set():
            now = now_ist()
            minute = now.replace(second=0, microsecond=0)
            live_now = self._is_market_live()
            try:
                cfg = self._safe_cfg()
                if not cfg:
                    self._stop.wait(1.0)
                    continue

                if live_now and minute != done_minute and now.second >= 3:
                    with self.feed._lock:
                        ids_snapshot = list(self.feed.ids.keys())
                    queue = sorted(ids_snapshot, key=self.feed._distance)
                    done_minute = minute
                if live_now and time.monotonic() >= next_quote:
                    next_quote = time.monotonic() + 1.0
                    self.feed._update_prices()
                if live_now and queue:
                    self.feed._update_candles(queue.pop(0))

                view = self.feed.day_view(cfg["timeframe"])
                trades = self.scan_fn(view, cfg["rules"])

                if bool(cfg.get("real_trade_on", False)) and live_now:
                    self._dispatch_real_orders(
                        trades,
                        (cfg.get("proxy_url") or "").strip(),
                        bool(cfg.get("use_super_order", True)),
                        int(getattr(cfg["rules"], "max_trades_per_day", MAX_TRADES_PER_DAY)),
                    )

                with self._lock:
                    self.snapshot["trades"] = trades
                    self.snapshot["view"] = view
                    self.snapshot["prices"] = dict(self.feed.price)
                    self.snapshot["updated_at"] = now
                    self.snapshot["error"] = ""
            except Exception as e:
                with self._lock:
                    self.snapshot["error"] = str(e)
            self._stop.wait(1.0)

    def _dispatch_real_orders(self, trades: list, proxy_url: str, use_super_order: bool, max_daily: int = MAX_TRADES_PER_DAY):
        day_str = self.scan_date.isoformat()
        for t in trades:
            order_key = (day_str, t.strike, f"{t.entry_time:%H:%M}")
            if t.status != "OPEN":
                continue
            with self._lock:
                already_handled = order_key in self.placed_real_keys
                day_placed_count = sum(1 for k in self.placed_real_keys if k[0] == day_str)
            if already_handled or day_placed_count >= max_daily:
                continue
            sec_id = self.feed.ids.get(t.strike)
            if not sec_id:
                with self._lock:
                    self.order_events.append(f"{now_ist():%H:%M:%S} SKIPPED: {t.strike} — missing security_id")
                continue
            if not proxy_url:
                with self._lock:
                    self.order_events.append(f"{now_ist():%H:%M:%S} BLOCKED: {t.strike} — TrueIP Proxy URL is empty")
                continue
            try:
                corr_id = f"YC_{t.strike.replace(' ', '')}_{t.entry_time:%H%M}"
                res = place_real_buy(
                    client_id=self.client_id,
                    token=self.access_token,
                    security_id=sec_id,
                    segment=self.feed.segment,
                    qty=t.qty,
                    entry_price=t.entry,
                    sl_price=t.stop,
                    target_price=t.target,
                    proxy_url=proxy_url,
                    use_super_order=use_super_order,
                    correlation_id=corr_id,
                )
                if isinstance(res, dict) and (res.get("orderId") or res.get("status") == "success"):
                    with self._lock:
                        self.placed_real_keys.add(order_key)
                    msg = f"{now_ist():%H:%M:%S} SENT: {t.strike} x {t.qty} @ ₹{t.entry:.2f} | ID: {res.get('orderId', 'OK')}"
                else:
                    with self._lock:
                        self.placed_real_keys.add(order_key)
                    msg = f"{now_ist():%H:%M:%S} REJECTED: {t.strike} — {dhan_error(res)}"
            except Exception as e:
                msg = f"{now_ist():%H:%M:%S} ERROR (retry): {t.strike} — {e}"
            with self._lock:
                self.order_events.append(msg)


# =============================================================================
# 3. MARKET STATUS + MUTUALLY EXCLUSIVE MODE STATE
# =============================================================================
def market_badge() -> tuple[str, str]:
    now = now_ist()
    t = now.strftime("%H:%M")
    if now.weekday() < 5 and "09:15" <= t <= "15:30":
        return "MARKET: LIVE", "green"
    if now.weekday() < 5 and "09:00" <= t < "09:15":
        return "MARKET: PRE-OPEN", "yellow"
    return "MARKET: CLOSED", "red"


st.session_state.setdefault("paper_trade_on", True)
st.session_state.setdefault("real_trade_on", False)
st.session_state.setdefault("trueip_proxy_url", DEFAULT_TRUEIP_PROXY)
st.session_state.setdefault("lq_nav", "Dashboard")
st.session_state.setdefault("always_auto_refresh", True)


def on_paper_toggle():
    if st.session_state.get("paper_trade_on"):
        st.session_state["real_trade_on"] = False


def on_real_toggle():
    if st.session_state.get("real_trade_on"):
        st.session_state["paper_trade_on"] = False


# =============================================================================
# 4. DAILY CE & PE FIXED-STRIKE ENTRY DETAILS SCANNER TABLE + TIMING LIST
# =============================================================================
def render_timing_list(df: pd.DataFrame):
    active_df = df[df["Entry Time"] != "-"] if "Entry Time" in df.columns else pd.DataFrame()
    if active_df.empty:
        st.caption("No triggered entries yet to list YC, Entry, and Exit times.")
        return
    items_html = []
    for _, r in active_df.iterrows():
        strike_txt = escape(str(r.get("Strike", "")))
        entry_num_txt = escape(str(r.get("Entries", "")))
        yc_t = escape(str(r.get("YC Time", "-")))
        ent_t = escape(str(r.get("Entry Time", "-")))
        ext_t = escape(str(r.get("Exit Time", "-")))
        ent_px = f"₹{float(r.get('Entry', 0)):,.2f}"
        ext_px = escape(str(r.get("Exit", "-")))
        res_txt = escape(str(r.get("Booked / SL", "OPEN")))
        items_html.append(
            f"<div class='lq-timing-item'>"
            f"<b>{strike_txt}</b> ({entry_num_txt}) &nbsp;•&nbsp; "
            f"YC: <b>{yc_t}</b> &nbsp;→&nbsp; "
            f"Entry: <b>{ent_t}</b> ({ent_px}) &nbsp;→&nbsp; "
            f"Exit: <b>{ext_t}</b> ({ext_px}) &nbsp;•&nbsp; "
            f"<span>{res_txt}</span>"
            f"</div>"
        )
    st.markdown("<div class='lq-timing-list'>" + "".join(items_html) + "</div>", unsafe_allow_html=True)


def render_full_entry_table_html(df: pd.DataFrame):
    rows = []
    for _, r in df.iterrows():
        opt_type = str(r.get("Side", ""))
        result_txt = str(r.get("Booked / SL", "OPEN"))
        pnl = float(r.get("P&L", 0))
        booked_prof = float(r.get("Booked Profit", 0))
        type_cls = "chip-ce" if opt_type == "CE" else "chip-pe"
        if result_txt.startswith("TARGET BOOKED"):
            row_cls, res_cls = "row-target", "chip-target"
        elif result_txt.startswith("SL HIT"):
            row_cls, res_cls = "row-sl", "chip-sl"
        else:
            row_cls, res_cls = "row-open", "chip-open"
        pnl_cls = "pnl-pos" if pnl > 0 else ("pnl-neg" if pnl < 0 else "pnl-neu")
        pnl_str = f"+₹{pnl:,.0f}" if pnl > 0 else (f"-₹{abs(pnl):,.0f}" if pnl < 0 else "₹0")
        booked_str = f"+₹{booked_prof:,.0f}" if booked_prof > 0 else "₹0"
        rows.append(
            f"<tr class='{row_cls}'>"
            f"<td><b>{escape(str(r.get('Strike', '')))}</b></td>"
            f"<td><span class='chip {type_cls}'>{escape(opt_type)}</span></td>"
            f"<td>{escape(str(r.get('YC Time', '')))}</td>"
            f"<td><b>{escape(str(r.get('Entry Time', '-')))}</b></td>"
            f"<td><b>{escape(str(r.get('Exit Time', '-')))}</b></td>"
            f"<td><b>₹{float(r.get('Entry', 0)):,.2f}</b></td>"
            f"<td>₹{float(r.get('SL', 0)):,.2f}</td>"
            f"<td>₹{float(r.get('Target', 0)):,.2f}</td>"
            f"<td><b>{int(r.get('Touches', 0))}</b></td>"
            f"<td><b>{escape(str(r.get('Entries', '')))}</b></td>"
            f"<td>{escape(str(r.get('Exit', '-')))}</td>"
            f"<td>₹{float(r.get('Peak', 0)):,.2f}</td>"
            f"<td>{int(r.get('Lots', 0))}</td>"
            f"<td><b>{int(r.get('Qty', 0))}</b></td>"
            f"<td><span class='chip {res_cls}'>{escape(result_txt)}</span></td>"
            f"<td class='pnl-pos'>{booked_str}</td>"
            f"<td class='{pnl_cls}'>{pnl_str}</td>"
            f"</tr>"
        )
    st.markdown(
        "<div class='lq-table-wrap'><table class='lq-table'><thead><tr>"
        "<th>Strike</th><th>Side</th><th>YC Time</th><th>Entry Time</th><th>Exit Time</th>"
        "<th>Entry</th><th>SL</th><th>Target</th><th>Touches</th><th>Entries</th><th>Exit</th>"
        "<th>Peak</th><th>Lots</th><th>Qty</th><th>Booked / SL</th><th>Booked Profit</th><th>P&amp;L</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>",
        unsafe_allow_html=True,
    )


# =============================================================================
# 5. SIDEBAR NAVIGATION + SCAN SETUP + YELLOW CANDLE RULES
# =============================================================================
@st.cache_data(ttl=15, show_spinner=False)
def fund_limits(client_id, token):
    try:
        data = dhanhq(DhanContext(client_id, token)).get_fund_limits().get("data") or {}
        return tuple(float(data.get(k) or 0) for k in ("availabelBalance", "utilizedAmount", "sodLimit"))
    except Exception:
        return None


@st.cache_data(ttl=5, show_spinner=False)
def order_book(client_id, token):
    try:
        res = dhanhq(DhanContext(client_id, token)).get_order_list()
        return res.get("data") or [] if res.get("status") == "success" else []
    except Exception:
        return []


def drop_feed():
    worker = st.session_state.pop("worker", None)
    if worker:
        worker.stop()
    feed = st.session_state.pop("feed", None)
    if feed:
        feed.stop()
    st.session_state.pop("feed_signature", None)
    st.session_state.pop("worker_signature", None)


def on_scan_param_change():
    st.session_state.pop("scan_failed", None)
    drop_feed()


NAV_ITEMS = ["Dashboard", "Date-Wise Search", "Account & Token", "Scanner & Proxy", "Settings"]
NAV_LABELS = {
    "Dashboard": "🏠   Dashboard",
    "Date-Wise Search": "📅   Date-Wise Search",
    "Account & Token": "🔑   Account & Token",
    "Scanner & Proxy": "◎   Scanner & Proxy",
    "Settings": "⚙   Yellow Candle Rules",
}

with st.sidebar:
    st.markdown(
        """
        <div class="lq-sb-brand">
          <div class="lq-sb-logo-box">
            <span style="font-size:1.15rem;">🟡</span>
          </div>
          <div>
            <div class="lq-sb-title">YELLOW CANDLE</div>
            <div class="lq-sb-sub">AUTO-TRADING BOT</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="lq-sb-sec"><span>Navigation</span></div>', unsafe_allow_html=True)
    with st.container(key="lq_nav_radio"):
        nav_choice = st.radio(
            "Navigation",
            NAV_ITEMS,
            key="lq_nav",
            label_visibility="collapsed",
            format_func=lambda n: NAV_LABELS[n],
        )

    dhan_client_id = st.session_state["dhan_client_id"]
    dhan_access_token = st.session_state["dhan_access_token"]
    tok_info = get_token_expiry_info(dhan_access_token)

    st.markdown('<div class="lq-sb-sec"><span>Scan Setup</span></div>', unsafe_allow_html=True)
    index_choice = st.selectbox("Index", ["NIFTY", "SENSEX"], key="sb_index", on_change=on_scan_param_change)
    scan_date = st.date_input("Scan Date", value=now_ist().date(), key="sb_scan_date", on_change=on_scan_param_change)
    try:
        expiries = expiries_from(load_contracts(index_choice), scan_date)
    except Exception as e:
        expiries = []
        st.caption(f"Expiry list did not load: {e}")
    expiry_choice = None
    if expiries:
        expiry_choice = st.selectbox(
            "Expiry", expiries,
            index=expiries.index(default_expiry(expiries, scan_date)),
            format_func=lambda d: f"{d:%d %b %Y}",
            key=f"expiry_{index_choice}_{scan_date}",
            on_change=on_scan_param_change,
        )
    timeframe = st.selectbox("Candle (min)", [1, 2, 3, 5], index=1, key="sb_tf")
    always_auto_refresh = st.checkbox("Always Auto-Refresh (Clock + UI)", key="always_auto_refresh")
    refresh_sec = st.selectbox("Auto-Refresh Interval (sec)", [1, 2, 5], index=0, key="sb_refresh_sec")
    run_scanner_clicked = st.button("▶  Run Scanner", key="lq_run_scanner", width="stretch")
    if run_scanner_clicked:
        on_scan_param_change()

    st.markdown('<div class="lq-sb-sec"><span>Trailing Option</span></div>', unsafe_allow_html=True)
    use_trailing_profit_lock = st.checkbox(
        "Enable Trailing Profit Lock (OFF = Fixed Entry/SL/Target)",
        value=False,
        key="use_trailing_profit_lock",
    )

    with st.expander("🎯 Price Range & TrueIP Proxy", expanded=(nav_choice == "Scanner & Proxy")):
        price_min = st.number_input("Min option price (₹)", value=125, step=5)
        price_max = st.number_input("Max option price (₹)", value=150, step=5)
        each_side = st.slider("Strikes searched each side", 6, 20, 12, on_change=on_scan_param_change)
        proxy_in = st.text_input(
            "TrueIP Proxy URL (IPv6)",
            value=st.session_state["trueip_proxy_url"],
            type="password",
            placeholder=DEFAULT_TRUEIP_PROXY,
        ).strip()
        if proxy_in and proxy_in != st.session_state["trueip_proxy_url"]:
            st.session_state["trueip_proxy_url"] = proxy_in
            save_proxy_only(st.session_state["lq_user"], proxy_in)
        elif not st.session_state["trueip_proxy_url"]:
            st.session_state["trueip_proxy_url"] = DEFAULT_TRUEIP_PROXY
        use_super_order = st.checkbox("Use Super Order (Entry + SL + Target)", value=True)

    with st.expander("🟡 Yellow Candle Rules", expanded=(nav_choice == "Settings")):
        max_yellow_range_pct = st.number_input("Max Yellow Candle Size %", min_value=0.1, max_value=50.0, value=10.0, step=0.5)
        max_sl_pct = st.number_input("Max SL %", min_value=0.5, max_value=50.0, value=15.0, step=0.5)
        max_wait_candles = st.number_input("Max Candles After Yellow Candle", min_value=1, max_value=30, value=12)
        require_green = st.checkbox("Require Green Trigger Candle", value=False)
        max_ce_per_day = st.number_input("Max CE Entries / Day", min_value=1, max_value=50, value=MAX_CE_PER_DAY, step=1)
        max_pe_per_day = st.number_input("Max PE Entries / Day", min_value=1, max_value=50, value=MAX_PE_PER_DAY, step=1)
        max_trades_per_day = st.number_input("Max Total Entries / Day", min_value=1, max_value=100, value=MAX_TRADES_PER_DAY, step=1)
        cooldown_candles = st.number_input("Cooling Period (bars) After Exit", min_value=0, max_value=30, value=5)
        risk_per_trade = st.number_input("Risk Budget Per Trade (₹)", value=2500, step=500)
        max_daily_loss = st.number_input("Max Daily Loss Cap (₹)", min_value=0.0, value=DEFAULT_MAX_DAILY_LOSS, step=500.0)
        max_entry_amount = st.number_input("Max Entry Value Per Trade (₹)", min_value=500.0, value=DEFAULT_MAX_ENTRY_AMOUNT, step=1000.0)
        target_amount = st.number_input("Fixed Target Profit (₹)", min_value=500.0, value=DEFAULT_TARGET_AMOUNT, step=500.0)
        max_profit_amount = st.number_input("Max Profit Cap (₹)", min_value=500.0, value=DEFAULT_MAX_PROFIT_AMOUNT, step=500.0)
        use_touch_fall_fast_sl = st.checkbox("Touch & Fall-Down Fast SL", value=True)
        fast_sl_profit_gate = st.number_input("Fast SL Profit Gate (₹)", min_value=100.0, value=DEFAULT_FAST_SL_PROFIT_GATE, step=250.0)
        fast_sl_max_loss = st.number_input("Fast SL Loss Cap (₹)", min_value=100.0, value=DEFAULT_FAST_SL_MAX_LOSS, step=250.0)
        trail_trigger_profit = st.number_input(
            "Trail Trigger Profit (₹)",
            min_value=100.0,
            value=DEFAULT_TRAIL_TRIGGER_PROFIT,
            step=500.0,
            disabled=not use_trailing_profit_lock,
        )
        trail_lock_profit = st.number_input(
            "Locked Profit Floor (₹)",
            min_value=0.0,
            value=DEFAULT_TRAIL_LOCK_PROFIT,
            step=250.0,
            disabled=not use_trailing_profit_lock,
        )
        max_sl_pts_100_to_200 = st.number_input("Max SL Pts (Entry 100-200)", min_value=0.5, value=15.0, step=0.5)
        max_sl_pts_200_to_400 = st.number_input("Max SL Pts (Entry 200-400)", min_value=0.5, value=20.0, step=0.5)
        skip_entry_above_400 = st.checkbox("Auto-Skip Entry Above 400", value=True)

    with st.expander("👤 Account & Dhan Token", expanded=(nav_choice == "Account & Token")):
        st.caption(f"User: **{st.session_state['lq_user']}**  •  Dhan: ••••{dhan_client_id[-4:]}")
        if tok_info["message"]:
            st.caption(tok_info["message"])
        new_cid = st.text_input("Update Dhan Client ID", value=dhan_client_id, key="sb_dhan_cid").strip()
        new_tok = st.text_input("Update Dhan Access Token", value=dhan_access_token, type="password", key="sb_dhan_tok").strip()
        if st.button("💾 Save & Remember Dhan Creds", width="stretch"):
            if new_cid and new_tok:
                st.session_state["dhan_client_id"] = new_cid
                st.session_state["dhan_access_token"] = new_tok
                save_dhan_creds(st.session_state["lq_user"], new_cid, new_tok, st.session_state["trueip_proxy_url"])
                fund_limits.clear()
                st.success("Dhan Client ID & Access Token saved for your login.")
                st.rerun()
        st.button("Forget saved Dhan creds", on_click=lambda: disconnect_dhan(forget_saved=True), width="stretch")
        st.button("Logout", on_click=logout, width="stretch")

    st.markdown(
        """
        <div class="lq-sb-wave">
          <svg viewBox="0 0 280 56" width="100%" height="56" xmlns="http://www.w3.org/2000/svg">
            <path d="M0,34 C70,10 145,54 280,22 L280,56 L0,56 Z" fill="#EAB308" fill-opacity="0.45"/>
            <path d="M0,42 C85,22 175,58 280,30 L280,56 L0,56 Z" fill="#38BDF8" fill-opacity="0.55"/>
          </svg>
        </div>
        <div class="lq-sb-ver">v3.2.0 &nbsp;|&nbsp; Yellow Candle Terminal</div>
        """,
        unsafe_allow_html=True,
    )

rule_values = dict(
    risk_per_trade=float(risk_per_trade),
    max_daily_loss=float(max_daily_loss),
    max_entry_amount=float(max_entry_amount),
    target_amount=float(target_amount),
    max_profit_amount=float(max_profit_amount),
    price_min=float(price_min),
    price_max=float(price_max),
    max_yellow_range_pct=float(max_yellow_range_pct),
    max_sl_pct=float(max_sl_pct),
    require_green=bool(require_green),
    max_wait_candles=int(max_wait_candles),
    cooldown_candles=int(cooldown_candles),
    max_ce_per_day=int(max_ce_per_day),
    max_pe_per_day=int(max_pe_per_day),
    max_trades_per_day=int(max_trades_per_day),
    use_trailing_profit_lock=bool(use_trailing_profit_lock),
    trail_trigger_profit=float(trail_trigger_profit),
    trail_lock_profit=float(trail_lock_profit),
    use_touch_fall_fast_sl=bool(use_touch_fall_fast_sl),
    fast_sl_profit_gate=float(fast_sl_profit_gate),
    fast_sl_max_loss=float(fast_sl_max_loss),
    max_sl_pts_100_to_200=float(max_sl_pts_100_to_200),
    max_sl_pts_200_to_400=float(max_sl_pts_200_to_400),
    skip_entry_above_400=bool(skip_entry_above_400),
)

# =============================================================================
# 6. HEADER + MODE TOGGLES
# =============================================================================
real_on_now = bool(st.session_state.get("real_trade_on", False))
paper_on_now = bool(st.session_state.get("paper_trade_on", True))
active_mode = "REAL" if real_on_now else ("PAPER" if paper_on_now else "OFF")
mode_label = {"REAL": "REAL TRADE: ON", "PAPER": "PAPER TRADE: ON", "OFF": "BOT: PAUSED"}[active_mode]
mode_color = {"REAL": "green", "PAPER": "green", "OFF": "yellow"}[active_mode]
mkt_label, mkt_color = market_badge()


def is_live() -> bool:
    now = now_ist()
    return scan_date == now.date() and now.weekday() < 5 and MARKET_OPEN <= now.time() <= dtime(15, 31)


def refresh_interval() -> int | None:
    if is_live() or bool(st.session_state.get("always_auto_refresh", True)):
        return int(st.session_state.get("sb_refresh_sec", 1))
    return None


def format_inr_signed(val: float) -> str:
    if val > 0:
        return f"+₹{val:,.0f}"
    if val < 0:
        return f"-₹{abs(val):,.0f}"
    return "₹0"


st.markdown(
    f"""
    <div class="lq-header">
        <div>
            <p class="lq-title">YELLOW CANDLE SCANNER 🟡</p>
            <p class="lq-subtitle">DAILY CE + PE FIXED STRIKES • RANGE ₹{price_min:.0f}–₹{price_max:.0f} • RISK ₹{risk_per_trade:,.0f} • TARGET ₹{target_amount:,.0f} • MAX PROFIT ₹{max_profit_amount:,.0f}</p>
        </div>
        <div class="lq-badges-row">
            <span class="lq-pill {mode_color}">{mode_label}</span>
            <span class="lq-pill green">🔗 DHAN: CONNECTED</span>
            <span class="lq-pill {mkt_color}">📅 {mkt_label}</span>
            <span class="lq-pill blue">{index_choice} ⌄</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)


@st.fragment(run_every=refresh_interval())
def render_status_bar():
    now = now_ist()
    total_pnl = float(st.session_state.get("single_source_pnl", 0.0))
    total_booked_prof = float(st.session_state.get("total_booked_profit", 0.0))
    entries_cnt = int(st.session_state.get("entries_count", 0))
    touches_cnt = int(st.session_state.get("touches_count", 0))
    booked_cnt = int(st.session_state.get("booked_count", 0))
    sl_cnt = int(st.session_state.get("sl_hit_count", 0))
    pnl_pill_cls = "green" if total_pnl >= 0 else "pink"
    st.markdown(
        f'<div class="lq-subbar">'
        f'<span class="lq-pill blue">🕒 IST: {now:%H:%M:%S}</span>'
        f'<span class="lq-pill blue">👆 TOUCHES: {touches_cnt}</span>'
        f'<span class="lq-pill blue">⚡ ENTRIES: {entries_cnt}</span>'
        f'<span class="lq-pill green">✓ BOOKED: {booked_cnt}</span>'
        f'<span class="lq-pill green">💰 BOOKED PROFIT: +₹{total_booked_prof:,.0f}</span>'
        f'<span class="lq-pill red">✕ SL HIT: {sl_cnt}</span>'
        f'<span class="lq-pill {pnl_pill_cls}">📈 P&amp;L: {format_inr_signed(total_pnl)}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )


render_status_bar()

if tok_info["status"] == "expired":
    st.error(f"⏰ {tok_info['message']}")
elif tok_info["status"] == "expiring_soon":
    st.warning(f"⏳ {tok_info['message']}")

m_left, m_right = st.columns(2)
with m_left:
    p_cls = "mode-card paper-active" if paper_on_now else "mode-card"
    st.markdown(f'<div class="{p_cls}">✈ <b>PAPER TRADE</b> — Turning ON auto-turns Real OFF</div>', unsafe_allow_html=True)
    st.toggle("ON PAPER TRADE", key="paper_trade_on", on_change=on_paper_toggle)
with m_right:
    r_cls = "mode-card real-active" if real_on_now else "mode-card"
    st.markdown(f'<div class="{r_cls}">❖ <b>REAL TRADE (DhanHQ NSE)</b> — Turning ON auto-turns Paper OFF</div>', unsafe_allow_html=True)
    st.toggle("ON REAL TRADE", key="real_trade_on", on_change=on_real_toggle)
if active_mode == "REAL":
    st.error("REAL TRADE ACTIVE: Live orders will be sent to DhanHQ through your TrueIP IPv6 proxy.")


# =============================================================================
# 7. DAILY CE & PE FIXED-STRIKE SCANNER VIEW
# =============================================================================
@st.fragment(run_every=refresh_interval())
def render_scanner():
    now = now_ist()
    if scan_date.weekday() >= 5:
        st.session_state["last_tick"] = now
        st.warning("NSE is closed on Saturday and Sunday. Select a trading day.")
        return
    if scan_date > now.date():
        st.session_state["last_tick"] = now
        st.info("Select today or a past trading day.")
        return
    if scan_date == now.date() and now.time() < MARKET_OPEN:
        st.session_state["last_tick"] = now
        st.info(f"Waiting for market open (09:15 IST). Time now: {now:%H:%M:%S}")
        return

    signature = (dhan_client_id, dhan_access_token, index_choice, scan_date, each_side, expiry_choice)
    feed = st.session_state.get("feed")

    if feed is None or st.session_state.get("feed_signature") != signature:
        failed = st.session_state.get("scan_failed")
        if failed and failed[0] == signature and time.time() - failed[1] < 10:
            st.session_state["last_tick"] = now
            st.error(failed[2] + " Retrying shortly.")
            return
        try:
            with st.spinner("Scanning daily CE & PE fixed strikes..."):
                drop_feed()
                feed = DayFeed(DhanData(dhan_client_id, dhan_access_token), index_choice, scan_date, each_side, expiry_choice)
                feed.load(load_contracts(index_choice))
        except Exception as e:
            err_str = str(e)
            if is_token_error_text(err_str):
                st.error(f"⏰ Dhan Token Expired / Invalid: {err_str}. Generate a new token on Dhan Web and update it in the sidebar.")
            else:
                st.error(err_str)
            st.session_state["scan_failed"] = (signature, time.time(), err_str)
            st.session_state["last_tick"] = now
            return
        st.session_state["feed"], st.session_state["feed_signature"] = feed, signature

    live = is_live()
    feed.set_range(price_min, price_max, live)
    rules = Rules(lot_size=feed.lot_size, **rule_values)
    current_cfg = {
        "timeframe": timeframe,
        "rules": rules,
        "real_trade_on": bool(st.session_state.get("real_trade_on", False)),
        "proxy_url": str(st.session_state.get("trueip_proxy_url") or DEFAULT_TRUEIP_PROXY),
        "use_super_order": bool(use_super_order),
    }

    worker = st.session_state.get("worker")
    if worker is None or st.session_state.get("worker_signature") != signature:
        if worker:
            worker.stop()
        worker = LiveRefreshWorker(
            feed=feed,
            scan_fn=scan_day,
            get_cfg=lambda c=current_cfg: c,
            client_id=dhan_client_id,
            access_token=dhan_access_token,
            scan_date=scan_date,
        )
        worker.update_config(current_cfg)
        worker.start()
        st.session_state["worker"] = worker
        st.session_state["worker_signature"] = signature
    else:
        worker.update_config(current_cfg)
        if not worker.is_alive():
            worker.start()

    snap = worker.get_snapshot()
    view = snap["view"] or feed.day_view(timeframe)
    day_trades = snap["trades"] if snap["view"] else scan_day(view, rules)
    with feed._lock:
        live_prices = {**dict(feed.price), **dict(snap["prices"] or {})}
    last_tick = now if refresh_interval() else (snap["updated_at"] or feed.updated_at or now)
    st.session_state["last_tick"] = last_tick

    if snap.get("error"):
        if is_token_error_text(snap["error"]):
            st.error(f"⏰ Dhan Token Expired / Invalid: {snap['error']}")
        else:
            st.warning(f"Backend refresh note: {snap['error']}")

    rows = []
    for t in day_trades:
        ltp = live_prices.get(t.strike)
        if ltp is None and t.strike in view and view[t.strike][2]:
            ltp = view[t.strike][2][-1].close
        rows.append(t.full_entry_row(live_ltp=ltp))

    df_scan = pd.DataFrame(rows)
    ce_strikes = sorted({t.strike for t in day_trades if t.side == "CE"})
    pe_strikes = sorted({t.strike for t in day_trades if t.side == "PE"})
    ce_label = ", ".join(ce_strikes) if ce_strikes else "NONE"
    pe_label = ", ".join(pe_strikes) if pe_strikes else "NONE"

    active_trades = [t for t in day_trades if t.entry_no > 0]
    touches_cnt = sum(
        next((x.level_touches_in_day for x in active_trades if x.strike == s), 0)
        for s in sorted({x.strike for x in active_trades})
    )
    entries_cnt = len(active_trades)
    booked_cnt = sum(1 for t in active_trades if t.booked_label == "TARGET BOOKED")
    sl_cnt = sum(1 for t in active_trades if t.booked_label == "SL HIT")
    total_booked_prof = float(df_scan["Booked Profit"].sum()) if not df_scan.empty else 0.0
    total_pnl = float(df_scan["P&L"].sum()) if not df_scan.empty else 0.0

    st.session_state["touches_count"] = touches_cnt
    st.session_state["entries_count"] = entries_cnt
    st.session_state["booked_count"] = booked_cnt
    st.session_state["sl_hit_count"] = sl_cnt
    st.session_state["total_booked_profit"] = total_booked_prof
    st.session_state["single_source_pnl"] = total_pnl

    st.markdown('<div class="lq-log-shell">', unsafe_allow_html=True)
    hdr_col, btn_col = st.columns([6.5, 0.6])
    with hdr_col:
        st.markdown(
            f'<div class="lq-log-top">'
            f'<span class="lq-log-title">CE: {escape(ce_label)} &nbsp;|&nbsp; PE: {escape(pe_label)} • {escape(index_choice)} • {scan_date:%d %b %Y} (₹{price_min:.0f}–₹{price_max:.0f})</span>'
            f'<span class="lq-log-meta">Touches: {touches_cnt} &nbsp;|&nbsp; Entries: {entries_cnt} &nbsp;|&nbsp; Booked: {booked_cnt} &nbsp;|&nbsp; SL Hit: {sl_cnt} &nbsp;|&nbsp; Booked Profit: +₹{total_booked_prof:,.0f} &nbsp;|&nbsp; Tick: {last_tick:%H:%M:%S}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with btn_col:
        if st.button("↻", key="lq_sync_refresh", help="Refresh scan"):
            on_scan_param_change()
            st.rerun()

    if df_scan.empty:
        st.info(f"No CE or PE strike formed a valid Yellow Candle inside ₹{price_min:.0f}–₹{price_max:.0f} on {scan_date:%d %b %Y}.")
    else:
        show_timing_list = st.toggle("Show Entry & Exit Timings List", value=True, key="show_entry_exit_list")
        if show_timing_list:
            render_timing_list(df_scan)
        render_full_entry_table_html(df_scan)
    st.markdown("</div>", unsafe_allow_html=True)

    if nav_choice == "Date-Wise Search":
        c_from, c_to, c_btn = st.columns([1.2, 1.2, 1.0])
        with c_from:
            from_dt = st.date_input("From Date", value=scan_date - timedelta(days=4), key="dw_from")
        with c_to:
            to_dt = st.date_input("To Date", value=scan_date, key="dw_to")
        with c_btn:
            st.write("")
            run_dw = st.button("🔎 Search Date Range", key="dw_run_btn", width="stretch")

        if run_dw or "dw_rows" in st.session_state:
            if run_dw and from_dt <= to_dt:
                trading_days = []
                cur = from_dt
                while cur <= to_dt and cur <= now_ist().date():
                    if cur.weekday() < 5:
                        trading_days.append(cur)
                    cur += timedelta(days=1)

                dw_rows = []
                dhan_client = DhanData(dhan_client_id, dhan_access_token)
                contracts_df = load_contracts(index_choice)
                with st.spinner("Scanning dates..."):
                    for d_item in trading_days:
                        try:
                            d_feed = DayFeed(dhan_client, index_choice, d_item, each_side, expiry_choice)
                            d_feed.load(contracts_df)
                            d_trades = scan_day(d_feed.day_view(timeframe), Rules(lot_size=d_feed.lot_size, **rule_values))
                            for tr_item in d_trades:
                                dw_rows.append({"Date": d_item.strftime("%Y-%m-%d"), **tr_item.full_entry_row()})
                        except Exception:
                            pass
                st.session_state["dw_rows"] = dw_rows

            if st.session_state.get("dw_rows"):
                st.dataframe(pd.DataFrame(st.session_state["dw_rows"]), hide_index=True, width="stretch")
            elif run_dw:
                st.info("No CE or PE setups found in the selected date range.")

    if active_mode == "REAL":
        book = order_book(dhan_client_id, dhan_access_token)
        if book:
            st.dataframe(pd.DataFrame(book), hide_index=True, width="stretch")


render_scanner()
