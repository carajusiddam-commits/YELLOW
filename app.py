from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field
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
MAX_CE_PER_DAY = 1
MAX_PE_PER_DAY = 1
MAX_TRADES_PER_DAY = 2
DEFAULT_TRAIL_TRIGGER_PROFIT = 7500.0
DEFAULT_TRAIL_LOCK_PROFIT = 1500.0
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
  <div class="tagline">Yellow Candle Breakout. Automated Execution. Capital Protection.</div>
  <div class="chips">
    <div class="signal"><span class="bull">▲ YELLOW HIGH BREAK</span> • 1 CE + 1 PE Max/Day</div>
    <div class="signal"><span class="bear">▼ BELOW SL EXIT</span> • T1–T9 (2R–10R) Targets</div>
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
# 0. TERMINAL THEME (Refined Pro Sidebar + Clean Terminal Cards)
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

    .cap-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 10px 0 12px 0; }
    @media (max-width: 1150px) { .cap-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    .cap-card { border-radius: 14px; padding: 13px 15px; background: #FFFFFF; box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
        border: 1px solid #E2E8F0; display: flex; align-items: center; gap: 12px; }
    .cap-card.tint-green { background: #F8FCFA; border-color: #BBF7D0; }
    .cap-card.tint-amber { background: #FFFDF7; border-color: #FDE68A; }
    .cap-card.tint-blue  { background: #F8FAFF; border-color: #BFDBFE; }
    .cap-card.tint-violet{ background: #FAF8FF; border-color: #DDD6FE; }
    .cap-icon { width: 40px; height: 40px; border-radius: 11px; display: flex; align-items: center; justify-content: center; font-size: 1.15rem; flex-shrink: 0; color: #FFFFFF; }
    .ic-green { background: #059669; } .ic-amber { background: #D97706; } .ic-blue { background: #2563EB; } .ic-violet { background: #7C3AED; }
    .cap-label { font-size: 0.68rem; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: #475569; }
    .cap-value { font-size: 1.36rem; font-weight: 800; font-family: 'JetBrains Mono', monospace; margin-top: 2px; line-height: 1.15; }

    .kpi-grid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; margin-bottom: 14px; }
    @media (max-width: 1100px) { .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    .kpi-tile { border-radius: 14px; padding: 13px 15px; box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
        display: flex; align-items: center; gap: 11px; border: 1px solid transparent; }
    .kt-blue   { background: #EEF2FF; border-color: #C7D2FE; color: #1E3A8A; }
    .kt-green  { background: #ECFDF5; border-color: #A7F3D0; color: #065F46; }
    .kt-red    { background: #FEF2F2; border-color: #FECACA; color: #991B1B; }
    .kt-orange { background: #FFFBEB; border-color: #FDE68A; color: #92400E; }
    .kt-purple { background: #F5F3FF; border-color: #DDD6FE; color: #5B21B6; }
    .kt-badge  { width: 38px; height: 38px; border-radius: 10px; background: rgba(15, 23, 42, 0.06);
        display: flex; align-items: center; justify-content: center; font-size: 1.1rem; flex-shrink: 0; }
    .kt-lbl    { font-size: 0.68rem; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; opacity: 0.85; }
    .kt-val    { font-size: 1.35rem; font-weight: 800; font-family: 'JetBrains Mono', monospace; line-height: 1.15; margin-top: 2px; }

    .val-green { color: #047857; } .val-red { color: #B91C1C; } .val-blue { color: #1D4ED8; } .val-yellow { color: #B45309; } .val-purple { color: #6D28D9; }

    .lq-log-shell { background: #FFFFFF; border: 1px solid var(--border-subtle); border-radius: 16px; padding: 16px 18px;
        box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04); margin-bottom: 14px; }
    .lq-log-top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 12px; }
    .lq-log-title { font-size: 1.0rem; font-weight: 800; letter-spacing: 0.03em; color: #0F172A; text-transform: uppercase; }
    .lq-log-meta { font-size: 0.74rem; color: #475569; font-family: 'JetBrains Mono', monospace; }
    .lq-section-header { display: flex; align-items: center; gap: 10px; margin: 16px 0 8px 0; padding-bottom: 6px; border-bottom: 1px solid var(--border-subtle); }
    .lq-section-title { font-size: 0.96rem; font-weight: 700; letter-spacing: 0.04em; color: #0F172A; text-transform: uppercase; }
    .lq-table-wrap { overflow-x: auto; border-radius: 12px; border: 1px solid #CBD5E1; background: #FFFFFF; margin-bottom: 8px; }
    table.lq-table { width: 100%; border-collapse: collapse; font-size: 0.8rem; font-family: 'JetBrains Mono', monospace; }
    table.lq-table thead tr { background: linear-gradient(90deg, #2563EB 0%, #3B82F6 100%); }
    table.lq-table th { padding: 10px 11px; text-align: left; color: #FFFFFF; font-family: 'Inter', sans-serif; font-size: 0.7rem; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase; }
    table.lq-table td { padding: 9px 11px; border-bottom: 1px solid #E2E8F0; color: #0F172A; white-space: nowrap; }
    table.lq-table tbody tr.row-target { background: #ECFDF5; }
    table.lq-table tbody tr.row-trail { background: #EFF6FF; }
    table.lq-table tbody tr.row-fastsl { background: #FFF7ED; }
    table.lq-table tbody tr.row-sl { background: #FEF2F2; }
    table.lq-table tbody tr.row-open { background: #FFFBEB; }
    .chip { display: inline-block; padding: 3px 8px; border-radius: 6px; font-size: 0.67rem; font-weight: 800; }
    .chip-ce { background: #DCFCE7; color: #047857; border: 1px solid #86EFAC; }
    .chip-pe { background: #FEE2E2; color: #B91C1C; border: 1px solid #FCA5A5; }
    .chip-yc { background: #FEF9C3; color: #854D0E; border: 1px solid #FDE047; margin-left: 4px; }
    .chip-tr { background: #E0E7FF; color: #3730A3; border: 1px solid #A5B4FC; margin-left: 4px; }
    .chip-fs { background: #FFEDD5; color: #9A3412; border: 1px solid #FDBA74; margin-left: 4px; }
    .chip-target { background: #DCFCE7; color: #047857; border: 1px solid #6EE7B7; }
    .chip-trail { background: #DBEAFE; color: #1E40AF; border: 1px solid #93C5FD; }
    .chip-fastsl { background: #FFEDD5; color: #9A3412; border: 1px solid #FDBA74; }
    .chip-sl { background: #FEE2E2; color: #B91C1C; border: 1px solid #FCA5A5; }
    .chip-open { background: #FEF3C7; color: #B45309; border: 1px solid #FCD34D; }
    .pnl-pos { color: #047857; font-weight: 800; } .pnl-neg { color: #DC2626; font-weight: 800; } .pnl-neu { color: #64748B; }
    </style>
    """,
    unsafe_allow_html=True,
)

# =============================================================================
# 1. YELLOW CANDLE STRATEGY ENGINE (Single-Sided Wick + Max Range % + T1-T9 + 1 CE/1 PE)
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
    target_amount: float = 10000.0
    price_min: float = 120.0
    price_max: float = 150.0
    max_yellow_range_pct: float = 10.0
    max_sl_pct: float = 15.0
    require_green: bool = True
    max_wait_candles: int = 12
    cooldown_candles: int = 5
    max_ce_per_day: int = MAX_CE_PER_DAY
    max_pe_per_day: int = MAX_PE_PER_DAY
    max_trades_per_day: int = MAX_TRADES_PER_DAY
    use_trailing_profit_lock: bool = True
    trail_trigger_profit: float = DEFAULT_TRAIL_TRIGGER_PROFIT
    trail_lock_profit: float = DEFAULT_TRAIL_LOCK_PROFIT
    use_touch_fall_fast_sl: bool = True
    fast_sl_profit_gate: float = DEFAULT_FAST_SL_PROFIT_GATE
    fast_sl_max_loss: float = DEFAULT_FAST_SL_MAX_LOSS
    max_sl_pts_100_to_200: float = 15.0
    max_sl_pts_200_to_400: float = 20.0
    skip_entry_above_400: bool = True
    mintick: float = 0.05


@dataclass
class TargetLevel:
    label: str
    r_multiple: int
    price: float
    profit: float
    reached: bool


@dataclass
class YellowSetup:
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
    tags: str = "YELLOW CANDLE"
    status: str = "OPEN"
    exit_time: datetime | None = None
    pnl: float = 0.0
    trail_locked: bool = False
    highest_target: str = "NONE"
    targets: list[TargetLevel] = field(default_factory=list)

    def row(self, live_ltp: float | None = None) -> dict:
        display_pnl = self.pnl
        if self.status == "OPEN" and live_ltp is not None and live_ltp > 0:
            display_pnl = (live_ltp - self.entry) * self.qty
        return {
            "Strike": self.strike,
            "Type": self.side,
            "Mode": self.mode,
            "Yellow Time": f"{self.yellow_time:%H:%M}",
            "Entry Time": f"{self.entry_time:%H:%M}",
            "Exit Time": f"{self.exit_time:%H:%M}" if self.exit_time else "-",
            "Entry": round(self.entry, 2),
            "SL": round(self.stop, 2),
            "Target": round(self.target, 2),
            "Max Tgt": self.highest_target,
            "LTP": round(live_ltp, 2) if (live_ltp is not None and live_ltp > 0) else "-",
            "Lots": self.lots,
            "Qty": self.qty,
            "Status": self.status,
            "P&L (₹)": round(display_pnl, 2),
            "Tags": self.tags,
        }


def _to_ticks(val: float, mintick: float) -> int:
    return int(round(val / mintick))


def evaluate_yellow_candle(c: Candle, rules: Rules) -> YellowSetup | None:
    """Valid Yellow Candle:
    1) Single-sided wick (not both upper & lower wick present)
    2) ((high - low) / high) * 100 <= max_yellow_range_pct
    """
    mt = rules.mintick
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
        candle_time=c.time,
        high=round(c.high, 2),
        low=round(c.low, 2),
        range_pts=round(c.high - c.low, 2),
        range_pct=round(range_pct, 2),
        wick_side=wick_side,
    )


def find_yellow_setups(candles: list[Candle], rules: Rules, ignore_price_range: bool = False) -> list[tuple[int, YellowSetup]]:
    out: list[tuple[int, YellowSetup]] = []
    for idx, c in enumerate(candles):
        if not ignore_price_range:
            in_range = (rules.price_min - EPS <= c.close <= rules.price_max + EPS) or (
                rules.price_min - EPS <= c.high <= rules.price_max + EPS
            )
            if not in_range:
                continue
        yc = evaluate_yellow_candle(c, rules)
        if yc is not None:
            out.append((idx, yc))
    return out


def _price_tier_ok(entry_price: float, sl_price: float, rules: Rules) -> bool:
    sl_pts = entry_price - sl_price
    if sl_pts <= 0.0:
        return False
    if entry_price > 400.0:
        return not rules.skip_entry_above_400
    if 200.0 < entry_price <= 400.0:
        return sl_pts <= rules.max_sl_pts_200_to_400 + EPS
    if 100.0 <= entry_price <= 200.0:
        return sl_pts <= rules.max_sl_pts_100_to_200 + EPS
    return True


def _build_t1_to_t9(entry: float, risk_pts: float, qty: int, subsequent: list[Candle]) -> list[TargetLevel]:
    max_high = max((b.high for b in subsequent), default=entry)
    levels_out: list[TargetLevel] = []
    for r in range(2, 11):  # 2R..10R => T1..T9
        t_price = round(entry + r * risk_pts, 2)
        t_profit = round(qty * (t_price - entry), 2)
        levels_out.append(
            TargetLevel(
                label=f"T{r - 1}",
                r_multiple=r,
                price=t_price,
                profit=t_profit,
                reached=max_high >= t_price - EPS,
            )
        )
    return levels_out


def _append_tag(existing: str, new_tag: str) -> str:
    parts = [p.strip() for p in (existing or "").split(",") if p.strip()]
    if new_tag and new_tag not in parts:
        parts.append(new_tag)
    return ", ".join(parts)


def levels(prev_high: float, prev_low: float, prev_close: float) -> dict:
    p = (prev_high + prev_low + prev_close) / 3
    day_range = prev_high - prev_low
    return {
        "P": p, "R1": 2 * p - prev_low, "R2": p + day_range,
        "S1": 2 * p - prev_high, "S2": p - day_range,
        "S3": prev_low - 2 * (prev_high - p), "PDC": prev_close, "PDC/2": prev_close / 2,
    }


def run_strike(
    candles: list[Candle],
    prev_day: tuple | None,
    rules: Rules,
    strike: str = "",
    side: str = "",
    unfinished_from: datetime | None = None,
) -> list[Trade]:
    """Yellow Candle strike engine:
    - Finds single-sided wick Yellow Candle within max_yellow_range_pct & price range
    - Entry triggers when a subsequent candle trades above Yellow Candle high (entry = yc.high)
    - Stop Loss = Yellow Candle low (below SL is exit: low < sl_price)
    - Builds T1..T9 (2R..10R) target ladder and applies risk/trailing/fast-SL controls
    """
    if not candles:
        return []

    trades: list[Trade] = []
    active_trade: Trade | None = None
    peak_high = 0.0
    cooldown_left = 0
    used_yellow_indices: set[int] = set()

    for i, c in enumerate(candles):
        if i > 0 and cooldown_left > 0 and active_trade is None:
            cooldown_left -= 1

        if active_trade is not None:
            peak_high = max(peak_high, c.high)
            peak_profit = max(0.0, (peak_high - active_trade.entry) * active_trade.qty)

            if rules.use_trailing_profit_lock and active_trade.qty > 0:
                unrealized_high_pnl = (c.high - active_trade.entry) * active_trade.qty
                if unrealized_high_pnl >= rules.trail_trigger_profit - EPS:
                    locked_sl = active_trade.entry + (rules.trail_lock_profit / active_trade.qty)
                    if locked_sl > active_trade.stop + EPS:
                        active_trade.stop = round(locked_sl, 2)
                        active_trade.trail_locked = True
                        active_trade.tags = _append_tag(active_trade.tags, f"TRAIL ₹{int(round(rules.trail_lock_profit))}")

            effective_sl = active_trade.stop
            fast_sl_triggered = False
            if (
                not active_trade.trail_locked
                and rules.use_touch_fall_fast_sl
                and active_trade.qty > 0
                and peak_profit < rules.fast_sl_profit_gate - EPS
            ):
                fast_sl_price = min(
                    active_trade.entry - rules.mintick,
                    max(active_trade.stop, active_trade.entry - (rules.fast_sl_max_loss / active_trade.qty)),
                )
                if fast_sl_price > effective_sl + EPS:
                    effective_sl = round(fast_sl_price, 2)
                    fast_sl_triggered = True

            # Below SL is exit
            if c.low < effective_sl - EPS:
                if active_trade.trail_locked:
                    active_trade.status = "TRAIL LOCK HIT"
                    active_trade.exit_time = c.time
                    active_trade.pnl = round((active_trade.stop - active_trade.entry) * active_trade.qty, 2)
                elif fast_sl_triggered:
                    active_trade.stop = effective_sl
                    active_trade.status = "FAST SL HIT"
                    active_trade.exit_time = c.time
                    active_trade.pnl = round((effective_sl - active_trade.entry) * active_trade.qty, 2)
                    active_trade.tags = _append_tag(active_trade.tags, f"FAST SL ₹{int(round(rules.fast_sl_max_loss))}")
                else:
                    active_trade.status = "SL HIT"
                    active_trade.exit_time = c.time
                    active_trade.pnl = round((active_trade.stop - active_trade.entry) * active_trade.qty, 2)

                subsequent = candles[i + 1 :]
                active_trade.targets = _build_t1_to_t9(
                    active_trade.entry,
                    max(rules.mintick, active_trade.entry - active_trade.stop),
                    active_trade.qty,
                    subsequent,
                )
                reached = [t for t in active_trade.targets if t.reached]
                active_trade.highest_target = f"{reached[-1].label} ({reached[-1].r_multiple}R)" if reached else "NONE"
                active_trade = None
                peak_high = 0.0
                cooldown_left = rules.cooldown_candles
                continue

            if c.high >= active_trade.target - EPS:
                active_trade.status = "TARGET HIT"
                active_trade.exit_time = c.time
                active_trade.pnl = round((active_trade.target - active_trade.entry) * active_trade.qty, 2)
                subsequent = candles[i + 1 :]
                active_trade.targets = _build_t1_to_t9(
                    active_trade.entry,
                    max(rules.mintick, active_trade.entry - active_trade.stop),
                    active_trade.qty,
                    subsequent,
                )
                reached = [t for t in active_trade.targets if t.reached]
                active_trade.highest_target = f"{reached[-1].label} ({reached[-1].r_multiple}R)" if reached else "NONE"
                active_trade = None
                peak_high = 0.0
                cooldown_left = rules.cooldown_candles
                continue

        if active_trade is None and cooldown_left == 0:
            if unfinished_from is not None and c.time >= unfinished_from:
                continue

            green_ok = (not rules.require_green) or (c.close > c.open + EPS)
            if not green_ok:
                continue

            # Look for an earlier valid Yellow Candle (within max_wait_candles) whose high is broken now
            start_j = max(0, i - rules.max_wait_candles)
            for j in range(start_j, i):
                if j in used_yellow_indices:
                    continue
                yc_bar = candles[j]
                in_rng = (rules.price_min - EPS <= yc_bar.close <= rules.price_max + EPS) or (
                    rules.price_min - EPS <= yc_bar.high <= rules.price_max + EPS
                )
                if not in_rng:
                    continue
                yc = evaluate_yellow_candle(yc_bar, rules)
                if yc is None:
                    continue

                entry_price = round(yc.high, 2)
                sl_price = round(yc.low, 2)
                risk_pts = round(entry_price - sl_price, 2)
                if risk_pts <= EPS:
                    continue
                sl_pct = (risk_pts / entry_price) * 100.0
                if sl_pct > rules.max_sl_pct + EPS:
                    continue
                if not (rules.price_min - EPS <= entry_price <= rules.price_max + EPS):
                    continue
                if not _price_tier_ok(entry_price, sl_price, rules):
                    continue

                if c.high > entry_price + EPS:
                    lots = max(1, int(round((rules.risk_per_trade / risk_pts) / rules.lot_size)))
                    qty = lots * rules.lot_size
                    target_price = round(entry_price + (rules.target_amount / qty), 2)
                    subsequent = candles[i + 1 :]
                    t_ladder = _build_t1_to_t9(entry_price, risk_pts, qty, subsequent)
                    reached = [t for t in t_ladder if t.reached]

                    tr = Trade(
                        strike=strike,
                        side=side,
                        mode=f"YC {yc.wick_side}",
                        yellow_time=yc.candle_time,
                        entry_time=c.time,
                        entry=entry_price,
                        stop=sl_price,
                        target=target_price,
                        lots=lots,
                        qty=qty,
                        tags=f"YELLOW CANDLE, {yc.range_pct:.1f}%",
                        status="OPEN",
                        pnl=round((c.close - entry_price) * qty, 2),
                        highest_target=f"{reached[-1].label} ({reached[-1].r_multiple}R)" if reached else "NONE",
                        targets=t_ladder,
                    )
                    trades.append(tr)
                    used_yellow_indices.add(j)
                    active_trade = tr
                    peak_high = c.high
                    break

    if active_trade is not None and candles:
        last_bar = candles[-1]
        subsequent_after_entry = []
        for idx_b, b in enumerate(candles):
            if b.time > active_trade.entry_time:
                subsequent_after_entry = candles[idx_b:]
                break
        risk_pts = max(rules.mintick, active_trade.entry - active_trade.stop)
        active_trade.targets = _build_t1_to_t9(active_trade.entry, risk_pts, active_trade.qty, subsequent_after_entry)
        reached = [t for t in active_trade.targets if t.reached]
        active_trade.highest_target = f"{reached[-1].label} ({reached[-1].r_multiple}R)" if reached else "NONE"
        active_trade.status = "OPEN AT EOD" if last_bar.time.hour >= 15 and last_bar.time.minute >= 25 else "OPEN"
        active_trade.exit_time = last_bar.time
        active_trade.pnl = round((last_bar.close - active_trade.entry) * active_trade.qty, 2)

    return trades


def scan_day(strikes: dict, rules: Rules) -> list[Trade]:
    """Enforces daily cap: at most 1 CE and 1 PE entry per day (max 2 entries/day)."""
    ce_candidates: list[Trade] = []
    pe_candidates: list[Trade] = []

    for label, (side, prev_day, candles, unfinished_from) in strikes.items():
        found = run_strike(candles, prev_day, rules, label, side, unfinished_from)
        for t in found:
            if rules.price_min - EPS <= t.entry <= rules.price_max + EPS:
                if (t.side or "").upper() == "CE":
                    ce_candidates.append(t)
                elif (t.side or "").upper() == "PE":
                    pe_candidates.append(t)

    ce_candidates.sort(key=lambda t: (t.entry_time, (t.entry - t.stop) / max(t.entry, rules.mintick)))
    pe_candidates.sort(key=lambda t: (t.entry_time, (t.entry - t.stop) / max(t.entry, rules.mintick)))

    max_ce = max(0, int(getattr(rules, "max_ce_per_day", MAX_CE_PER_DAY)))
    max_pe = max(0, int(getattr(rules, "max_pe_per_day", MAX_PE_PER_DAY)))
    max_total = max(0, int(getattr(rules, "max_trades_per_day", MAX_TRADES_PER_DAY)))

    selected: list[Trade] = []
    selected.extend(ce_candidates[:max_ce])
    selected.extend(pe_candidates[:max_pe])
    selected.sort(key=lambda t: (t.entry_time, t.side))
    return selected[:max_total]


# =============================================================================
# 2. DHAN DATA + FAST PARALLEL LOADER + REAL ORDER EXECUTION
# =============================================================================
SCRIP_URL = "https://images.dhan.co/api-data/api-scrip-master.csv"
MARKET_OPEN, MARKET_CLOSE = dtime(9, 15), dtime(15, 30)
AUTO_REFRESH_START = dtime(9, 14)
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

    def prev_day_view(self, timeframe: int) -> dict:
        with self._lock:
            prev_snap = {label: sorted(bars) for label, bars in self.prev_bars.items()}
        out = {}
        for label, bars in prev_snap.items():
            if bars:
                out[label] = (self.sides[label], group(bars, timeframe))
        return out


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
# 4. TABLES
# =============================================================================
def render_strike_table_html(df: pd.DataFrame):
    rows = []
    for _, r in df.iterrows():
        opt_type = str(r.get("Type", ""))
        pnl = float(r.get("Net P&L (₹)", 0))
        type_cls = "chip-ce" if opt_type == "CE" else "chip-pe"
        pnl_cls = "pnl-pos" if pnl > 0 else ("pnl-neg" if pnl < 0 else "pnl-neu")
        pnl_str = f"+₹{pnl:,.0f}" if pnl > 0 else (f"-₹{abs(pnl):,.0f}" if pnl < 0 else "₹0")
        rows.append(
            f"<tr><td><b>{r.get('Strike','')}</b></td><td><span class='chip {type_cls}'>{opt_type}</span></td>"
            f"<td>₹{float(r.get('9:15 Price (₹)',0)):,.2f}</td>"
            f"<td>₹{float(r.get('Last Price (₹)',0)):,.2f}</td><td>{int(r.get('Entries',0))}</td>"
            f"<td class='val-green'><b>{int(r.get('Target Hit',0))}</b></td>"
            f"<td class='val-red'><b>{int(r.get('SL Hit',0))}</b></td>"
            f"<td class='{pnl_cls}'>{pnl_str}</td></tr>"
        )
    st.markdown(
        f"<div class='lq-table-wrap'><table class='lq-table'><thead><tr>"
        f"<th>Strike</th><th>Type</th><th>9:15 Price</th><th>Last Price</th>"
        f"<th>Entries</th><th>Target</th><th>SL</th><th>Net P&amp;L</th></tr></thead><tbody>"
        + "".join(rows) + "</tbody></table></div>",
        unsafe_allow_html=True,
    )


def render_trade_log_html(df: pd.DataFrame):
    rows = []
    for _, r in df.iterrows():
        status, opt_type = str(r.get("Status", "")), str(r.get("Type", ""))
        pnl = float(r.get("P&L (₹)", 0))
        ltp_val = r.get("LTP", "-")
        ltp_str = f"₹{float(ltp_val):,.2f}" if isinstance(ltp_val, (int, float)) else str(ltp_val)
        if status == "TARGET HIT":
            row_cls, st_cls = "row-target", "chip-target"
        elif status == "TRAIL LOCK HIT":
            row_cls, st_cls = "row-trail", "chip-trail"
        elif status == "FAST SL HIT":
            row_cls, st_cls = "row-fastsl", "chip-fastsl"
        elif status == "SL HIT":
            row_cls, st_cls = "row-sl", "chip-sl"
        else:
            row_cls, st_cls = "row-open", "chip-open"
        type_cls = "chip-ce" if opt_type == "CE" else "chip-pe"
        pnl_cls = "pnl-pos" if pnl > 0 else ("pnl-neg" if pnl < 0 else "pnl-neu")
        pnl_str = f"+₹{pnl:,.0f}" if pnl > 0 else (f"-₹{abs(pnl):,.0f}" if pnl < 0 else "₹0")
        tags_str = str(r.get("Tags") or "")
        tag_badges = ""
        for part in [p.strip() for p in tags_str.split(",") if p.strip()]:
            if "YELLOW" in part:
                tag_badges += f"<span class='chip chip-yc'>{escape(part)}</span>"
            elif part.startswith("FAST SL"):
                tag_badges += f"<span class='chip chip-fs'>{escape(part)}</span>"
            else:
                tag_badges += f"<span class='chip chip-tr'>{escape(part)}</span>"
        rows.append(
            f"<tr class='{row_cls}'><td><b>{r.get('Strike','')}</b>{tag_badges}</td>"
            f"<td><span class='chip {type_cls}'>{opt_type}</span></td>"
            f"<td>{r.get('Mode','')}</td><td>{r.get('Yellow Time','-')}</td>"
            f"<td>{r.get('Entry Time','')}</td><td>{r.get('Exit Time','')}</td>"
            f"<td>₹{float(r.get('Entry',0)):,.2f}</td><td>₹{float(r.get('SL',0)):,.2f}</td>"
            f"<td>₹{float(r.get('Target',0)):,.2f}</td><td>{r.get('Max Tgt','-')}</td>"
            f"<td>{ltp_str}</td><td>{int(r.get('Lots',0))}</td><td>{int(r.get('Qty',0))}</td>"
            f"<td><span class='chip {st_cls}'>{status}</span></td>"
            f"<td class='{pnl_cls}'>{pnl_str}</td></tr>"
        )
    st.markdown(
        "<div class='lq-table-wrap'><table class='lq-table'><thead><tr>"
        "<th>Strike</th><th>Opt</th><th>Mode</th><th>YC Time</th><th>Entry Time</th><th>Exit Time</th>"
        "<th>Entry</th><th>SL</th><th>Target</th><th>Max Tgt</th><th>LTP</th><th>Lots</th><th>Qty</th><th>Status</th><th>P&amp;L</th>"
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


NAV_ITEMS = ["Dashboard", "Date-Wise Search", "Account & Token", "Scanner & Proxy", "Trade Log", "Settings"]
NAV_LABELS = {
    "Dashboard": "🏠   Dashboard",
    "Date-Wise Search": "📅   Date-Wise Search",
    "Account & Token": "🔑   Account & Token",
    "Scanner & Proxy": "◎   Scanner & Proxy",
    "Trade Log": "☰   Trade Log",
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

    with st.expander("🎯 Price Range & TrueIP Proxy", expanded=(nav_choice == "Scanner & Proxy")):
        price_min = st.number_input("Min option price (₹)", value=120, step=5)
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
        max_yellow_range_pct = st.number_input("Max Yellow Candle Range %", min_value=0.5, max_value=50.0, value=10.0, step=0.5)
        max_sl_pct = st.number_input("Max SL %", min_value=0.5, max_value=50.0, value=15.0, step=0.5)
        max_wait_candles = st.number_input("Max Candles After Yellow Candle", min_value=1, max_value=30, value=12)
        require_green = st.checkbox("Require Green Breakout Candle", value=True)
        max_ce_per_day = st.number_input("Max CE Entries / Day", min_value=0, max_value=5, value=MAX_CE_PER_DAY, step=1)
        max_pe_per_day = st.number_input("Max PE Entries / Day", min_value=0, max_value=5, value=MAX_PE_PER_DAY, step=1)
        max_trades_per_day = st.number_input("Max Total Entries / Day", min_value=1, max_value=10, value=MAX_TRADES_PER_DAY, step=1)
        cooldown_candles = st.number_input("Cooling Period (bars) After Exit", min_value=0, max_value=30, value=5)
        risk_per_trade = st.number_input("Risk Budget Per Trade (₹)", value=2500, step=500)
        target_amount = st.number_input("Target Profit (₹)", value=10000, step=500)
        use_touch_fall_fast_sl = st.checkbox("Touch & Fall-Down Fast SL", value=True)
        fast_sl_profit_gate = st.number_input("Fast SL Profit Gate (₹)", min_value=100.0, value=DEFAULT_FAST_SL_PROFIT_GATE, step=250.0)
        fast_sl_max_loss = st.number_input("Fast SL Loss Cap (₹)", min_value=100.0, value=DEFAULT_FAST_SL_MAX_LOSS, step=250.0)
        use_trailing_profit_lock = st.checkbox("Trailing Profit Lock", value=True)
        trail_trigger_profit = st.number_input("Trail Trigger Profit (₹)", min_value=100.0, value=DEFAULT_TRAIL_TRIGGER_PROFIT, step=500.0)
        trail_lock_profit = st.number_input("Locked Profit Floor (₹)", min_value=0.0, value=DEFAULT_TRAIL_LOCK_PROFIT, step=250.0)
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
        <div class="lq-sb-ver">v3.0.0 &nbsp;|&nbsp; Yellow Candle Terminal</div>
        """,
        unsafe_allow_html=True,
    )

rule_values = dict(
    risk_per_trade=float(risk_per_trade),
    target_amount=float(target_amount),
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
# 6. HEADER + SINGLE-SOURCE LIVE P&L PILL + MODE TOGGLES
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
            <p class="lq-title">YELLOW CANDLE BOT 🟡</p>
            <p class="lq-subtitle">LIVE DHANHQ / NSE SCANNER • MAX 1 CE + 1 PE / DAY</p>
        </div>
        <div class="lq-badges-row">
            <span class="lq-pill {mode_color}">🎓 {mode_label}</span>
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
    last_tick = st.session_state.get("last_tick")
    age_txt = f"{max(0, int((now - last_tick).total_seconds()))}s ago" if last_tick else ("LIVE" if is_live() else "ACTIVE")
    total_pnl = float(st.session_state.get("single_source_pnl", 0.0))
    pnl_pill_cls = "green" if total_pnl >= 0 else "pink"
    st.markdown(
        f'<div class="lq-subbar">'
        f'<span class="lq-pill blue">🕒 IST: {now:%H:%M:%S}</span>'
        f'<span class="lq-pill">📡 TICK: {age_txt}</span>'
        f'<span class="lq-pill {pnl_pill_cls}">📈 LIVE P&amp;L: {format_inr_signed(total_pnl)}</span>'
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
# 7. DASHBOARD + DATE-WISE SCANNER + T1-T9 LADDER
# =============================================================================
def render_t1_t9_table(trade_obj: Trade):
    risk_pts = max(0.05, round(trade_obj.entry - trade_obj.stop, 2))
    ladder = trade_obj.targets or _build_t1_to_t9(trade_obj.entry, risk_pts, trade_obj.qty, [])
    rows = [
        {
            "Target": tl.label,
            "R": f"{tl.r_multiple}R",
            "Price (₹)": f"₹{tl.price:,.2f}",
            "Profit (₹)": f"+₹{tl.profit:,.2f}",
            "Reached": "YES" if tl.reached else "NO",
        }
        for tl in ladder
    ]
    st.dataframe(rows, hide_index=True, width="stretch")


@st.fragment(run_every=refresh_interval())
def render_dashboard():
    funds = fund_limits(dhan_client_id, dhan_access_token) or (0.0, 0.0, 0.0)
    total_pnl = float(st.session_state.get("single_source_pnl", 0.0))
    pnl_color_cls = "val-green" if total_pnl >= 0 else "val-red"

    st.markdown(
        f"""<div class="cap-grid">
        <div class="cap-card tint-green"><div class="cap-icon ic-green">👛</div><div><div class="cap-label">Available Capital (Dhan)</div><div class="cap-value val-green">₹{funds[0]:,.2f}</div></div></div>
        <div class="cap-card tint-amber"><div class="cap-icon ic-amber">🥞</div><div><div class="cap-label">Margin Utilized</div><div class="cap-value val-yellow">₹{funds[1]:,.2f}</div></div></div>
        <div class="cap-card tint-blue"><div class="cap-icon ic-blue">🛡️</div><div><div class="cap-label">Start-of-Day Limit</div><div class="cap-value val-blue">₹{funds[2]:,.2f}</div></div></div>
        <div class="cap-card tint-violet"><div class="cap-icon ic-violet">📈</div><div><div class="cap-label">Total P&amp;L (Live)</div><div class="cap-value {pnl_color_cls}">₹{total_pnl:,.0f}</div></div></div>
        </div>""",
        unsafe_allow_html=True,
    )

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
        auto_note = "Auto-refresh active (live clock + UI ticking)." if refresh_interval() else "Auto-refresh paused."
        st.info(f"Waiting for the first candle. Strikes are selected at 9:16. Time now: {now:%H:%M:%S} • {auto_note}")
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
            with st.spinner("Fast-loading candles across CE and PE strikes..."):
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
    if feed.failed:
        st.warning("Some strikes did not load. Press Run Scanner. " + "; ".join(feed.failed[:3]))

    trade_rows = []
    for t in day_trades:
        ltp = live_prices.get(t.strike)
        if ltp is None and t.strike in view and view[t.strike][2]:
            ltp = view[t.strike][2][-1].close
        trade_rows.append(t.row(live_ltp=ltp))

    trades = pd.DataFrame(trade_rows)
    status_col = trades["Status"] if not trades.empty else pd.Series(dtype=str)
    t_cnt = int(status_col.isin(["TARGET HIT", "TRAIL LOCK HIT"]).sum())
    s_cnt = int(status_col.isin(["SL HIT", "FAST SL HIT"]).sum())
    o_cnt = int(status_col.isin(["OPEN", "OPEN AT EOD"]).sum())
    computed_total_pnl = float(trades["P&L (₹)"].sum()) if not trades.empty else 0.0
    st.session_state["single_source_pnl"] = computed_total_pnl
    win = t_cnt / (t_cnt + s_cnt) * 100 if t_cnt + s_cnt else 0.0

    st.markdown(
        f"""<div class="kpi-grid">
        <div class="kpi-tile kt-blue"><div class="kt-badge">🟡</div><div><div class="kt-lbl">Entries (Max {rules.max_ce_per_day}CE+{rules.max_pe_per_day}PE)</div><div class="kt-val">{len(trades)}</div></div></div>
        <div class="kpi-tile kt-green"><div class="kt-badge">✓</div><div><div class="kt-lbl">Target / Trail Wins</div><div class="kt-val">{t_cnt}</div></div></div>
        <div class="kpi-tile kt-red"><div class="kt-badge">✕</div><div><div class="kt-lbl">Stop Loss Hits</div><div class="kt-val">{s_cnt}</div></div></div>
        <div class="kpi-tile kt-orange"><div class="kt-badge">⏳</div><div><div class="kt-lbl">Open</div><div class="kt-val">{o_cnt}</div></div></div>
        <div class="kpi-tile kt-purple"><div class="kt-badge">🏆</div><div><div class="kt-lbl">Win Rate</div><div class="kt-val">{win:.1f}%</div></div></div>
        </div>""",
        unsafe_allow_html=True,
    )

    # Previous Day Yellow Candles
    prev_map = feed.prev_day_view(timeframe)
    prev_yc_rows = []
    for lbl, (p_side, p_bars) in sorted(prev_map.items()):
        for _, yc in find_yellow_setups(p_bars, rules):
            prev_yc_rows.append({
                "Strike": lbl,
                "Type": p_side,
                "Prev YC Time": f"{yc.candle_time:%H:%M}",
                "Wick": yc.wick_side,
                "Entry (High)": yc.high,
                "SL (Low)": yc.low,
                "Range %": f"{yc.range_pct:.2f}%",
            })
    if prev_yc_rows:
        st.markdown('<div class="lq-section-header"><span class="lq-section-title">🟡 Previous Session Yellow Candles</span></div>', unsafe_allow_html=True)
        st.dataframe(pd.DataFrame(prev_yc_rows), hide_index=True, width="stretch")

    log_title = "PAPER TRADE LOG" if active_mode == "PAPER" else "SIGNAL / REAL TRADE LOG"
    log_title += f" - {timeframe}-MIN YELLOW CANDLES - {feed.expiry:%d %b} EXPIRY"
    iv = refresh_interval()
    auto_tag = f"auto-refresh {iv}s ON (live market)" if (live and iv) else (f"auto-refresh {iv}s ON (always active)" if iv else "auto-refresh OFF")
    age_txt = f" ({max(0, int((now_ist() - last_tick).total_seconds()))}s ago)" if (iv and last_tick) else ""
    day_state = f"LIVE • last tick {last_tick:%H:%M:%S}{age_txt}" if (live and last_tick) else f"SCAN DATE {scan_date:%d %b %Y} • TICK {last_tick:%H:%M:%S}{age_txt}"
    meta_text = f"{day_state} • {auto_tag} • Expiry {feed.expiry:%d %b %Y} • Lot {feed.lot_size} • Range ₹{price_min:.0f}-₹{price_max:.0f} • Max YC {rules.max_yellow_range_pct:.1f}% • Max {rules.max_ce_per_day} CE + {rules.max_pe_per_day} PE/day"

    st.markdown('<div class="lq-log-shell">', unsafe_allow_html=True)
    hdr_col, btn_col = st.columns([6.5, 0.6])
    with hdr_col:
        st.markdown(
            f'<div class="lq-log-top">'
            f'<span class="lq-log-title">📊 {escape(log_title)}</span>'
            f'<span class="lq-log-meta">{escape(meta_text)}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with btn_col:
        if st.button("↻", key="lq_sync_refresh", help="Reload full day / Sync UI"):
            on_scan_param_change()
            st.rerun()

    if trades.empty:
        st.info("No Yellow Candle entry yet.")
    else:
        render_trade_log_html(trades)
    st.markdown("</div>", unsafe_allow_html=True)

    # T1..T9 (2R..10R) Target Ladder for Selected Day Trades
    if day_trades:
        st.markdown('<div class="lq-section-header"><span class="lq-section-title">🎯 T1–T9 (2R–10R) Target Ladder</span></div>', unsafe_allow_html=True)
        for tr in day_trades:
            with st.expander(f"{tr.strike} ({tr.side}) — Entry ₹{tr.entry:.2f} | SL ₹{tr.stop:.2f} | Qty {tr.qty} | Highest: {tr.highest_target}", expanded=True):
                render_t1_t9_table(tr)

    if snap.get("order_events"):
        st.markdown('<div class="lq-section-header"><span class="lq-section-title">📡 Backend Order Dispatch Log</span></div>', unsafe_allow_html=True)
        for ev in snap["order_events"]:
            st.code(ev, language=None)

    if nav_choice in ("Dashboard", "Date-Wise Search", "Scanner & Proxy", "Trade Log"):
        st.markdown('<div class="lq-section-header"><span class="lq-section-title">🔍 Check one strike (compare with its TradingView chart)</span></div>', unsafe_allow_html=True)
        pick = st.selectbox("Strike", sorted(view), index=None, placeholder="Choose a strike, for example 25250 PE", key="check_strike")
        if pick:
            side, prev, bars, unfinished = view[pick]
            own = run_strike(bars, prev, rules, pick, side, unfinished)
            st.caption(f"All Yellow Candle signals of {pick}, expiry {feed.expiry:%d %b %Y}.")
            if own:
                own_ltp = live_prices.get(pick, bars[-1].close if bars else None)
                render_trade_log_html(pd.DataFrame([t.row(live_ltp=own_ltp) for t in own]))
                for tr in own:
                    st.caption(f"T1–T9 Targets for {pick} @ Entry ₹{tr.entry:.2f} / SL ₹{tr.stop:.2f}:")
                    render_t1_t9_table(tr)
            else:
                st.info("No Yellow Candle entry on this strike.")
            st.caption("Levels: " + "  •  ".join(f"{name} {value:.2f}" for name, value in levels(*prev).items()))

        rows = []
        for label, (side, prev, bars, _) in view.items():
            mine = trades[trades["Strike"] == label] if not trades.empty else trades
            in_range = any(b.low <= price_max and b.high >= price_min for b in bars)
            if not (in_range or len(mine)):
                continue
            rows.append({
                "Strike": label,
                "Type": side,
                "9:15 Price (₹)": bars[0].open,
                "Last Price (₹)": live_prices.get(label, bars[-1].close),
                "Entries": len(mine),
                "Target Hit": int(mine["Status"].isin(["TARGET HIT", "TRAIL LOCK HIT"]).sum()) if len(mine) else 0,
                "SL Hit": int(mine["Status"].isin(["SL HIT", "FAST SL HIT"]).sum()) if len(mine) else 0,
                "Net P&L (₹)": float(mine["P&L (₹)"].sum()) if len(mine) else 0.0,
            })
        st.markdown(f'<div class="lq-section-header"><span class="lq-section-title">🎯 Strikes that traded in ₹{price_min}-₹{price_max} (CE + PE)</span></div>', unsafe_allow_html=True)
        if rows:
            render_strike_table_html(pd.DataFrame(rows).sort_values("Strike"))
        else:
            st.info("No strike has traded in your price range.")

    # Date-Wise Multi-Day Search
    if nav_choice == "Date-Wise Search":
        st.markdown('<div class="lq-section-header"><span class="lq-section-title">📅 Date-Wise Multi-Day Yellow Candle Search</span></div>', unsafe_allow_html=True)
        c_from, c_to, c_btn = st.columns([1.2, 1.2, 1.0])
        with c_from:
            from_dt = st.date_input("From Date", value=scan_date - timedelta(days=4), key="dw_from")
        with c_to:
            to_dt = st.date_input("To Date", value=scan_date, key="dw_to")
        with c_btn:
            st.write("")
            run_dw = st.button("🔎 Search Date Range", key="dw_run_btn", width="stretch")

        if run_dw or "dw_results_df" in st.session_state:
            if run_dw:
                if from_dt > to_dt:
                    st.error("From Date must be on or before To Date.")
                else:
                    trading_days = []
                    cur = from_dt
                    while cur <= to_dt and cur <= now_ist().date():
                        if cur.weekday() < 5:
                            trading_days.append(cur)
                        cur += timedelta(days=1)

                    dw_summary = []
                    dw_all_trades = []
                    dhan_client = DhanData(dhan_client_id, dhan_access_token)
                    contracts_df = load_contracts(index_choice)

                    with st.spinner(f"Scanning {len(trading_days)} trading day(s) for Yellow Candles..."):
                        for d_item in trading_days:
                            try:
                                d_feed = DayFeed(dhan_client, index_choice, d_item, each_side, expiry_choice)
                                d_feed.load(contracts_df)
                                d_view = d_feed.day_view(timeframe)
                                d_rules = Rules(lot_size=d_feed.lot_size, **rule_values)
                                d_trades = scan_day(d_view, d_rules)
                                ce_tr = next((t for t in d_trades if t.side == "CE"), None)
                                pe_tr = next((t for t in d_trades if t.side == "PE"), None)
                                day_net = round(sum(t.pnl for t in d_trades), 2)
                                dw_summary.append({
                                    "Date": d_item.strftime("%Y-%m-%d (%a)"),
                                    "CE Trade": f"{ce_tr.strike} @ {ce_tr.entry:.2f} (SL {ce_tr.stop:.2f})" if ce_tr else "-",
                                    "CE P&L (₹)": ce_tr.pnl if ce_tr else 0.0,
                                    "PE Trade": f"{pe_tr.strike} @ {pe_tr.entry:.2f} (SL {pe_tr.stop:.2f})" if pe_tr else "-",
                                    "PE P&L (₹)": pe_tr.pnl if pe_tr else 0.0,
                                    "Entries": len(d_trades),
                                    "Day P&L (₹)": day_net,
                                })
                                for tr_item in d_trades:
                                    dw_all_trades.append({
                                        "Date": d_item.strftime("%Y-%m-%d"),
                                        **tr_item.row(),
                                    })
                            except Exception as exc:
                                dw_summary.append({
                                    "Date": d_item.strftime("%Y-%m-%d (%a)"),
                                    "CE Trade": f"N/A ({exc})",
                                    "CE P&L (₹)": 0.0,
                                    "PE Trade": "-",
                                    "PE P&L (₹)": 0.0,
                                    "Entries": 0,
                                    "Day P&L (₹)": 0.0,
                                })

                    st.session_state["dw_results_df"] = pd.DataFrame(dw_summary)
                    st.session_state["dw_trades_df"] = pd.DataFrame(dw_all_trades)

            if "dw_results_df" in st.session_state and not st.session_state["dw_results_df"].empty:
                st.dataframe(st.session_state["dw_results_df"], hide_index=True, width="stretch")
            if "dw_trades_df" in st.session_state and not st.session_state["dw_trades_df"].empty:
                st.markdown('<div class="lq-section-header"><span class="lq-section-title">📋 Date-Wise Trade Details</span></div>', unsafe_allow_html=True)
                st.dataframe(st.session_state["dw_trades_df"], hide_index=True, width="stretch")

    if active_mode == "REAL":
        st.markdown('<div class="lq-section-header"><span class="lq-section-title">📘 Live DhanHQ Order Book</span></div>', unsafe_allow_html=True)
        book = order_book(dhan_client_id, dhan_access_token)
        if book:
            st.dataframe(pd.DataFrame(book), hide_index=True, width="stretch")
        else:
            st.info("No orders in your DhanHQ order book today.")


render_dashboard()
