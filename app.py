import os
import time as pytime
from datetime import datetime, time as dtime
from typing import Dict, List, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import streamlit as st

IST = ZoneInfo("Asia/Kolkata")

st.set_page_config(
    page_title="CE & PE ₹100–₹130 Live Strike Scanner",
    page_icon="🎯",
    layout="wide",
)

st.markdown(
    """
    <style>
        .block-container {padding-top: 1.1rem; padding-bottom: 1.4rem;}
        .sig-buy {color: #22c55e; font-weight: 700;}
        .sig-watch {color: #eab308; font-weight: 600;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ==============================================================================
# 1. INSTRUMENT & LOT CONFIG
# ==============================================================================
UNDERLYINGS: Dict[str, Dict] = {
    "NIFTY": {"scrip": 13, "seg": "IDX_I", "lot": 65, "spot_base": 24650.0, "step": 50},
    "SENSEX": {"scrip": 51, "seg": "IDX_I", "lot": 20, "spot_base": 81200.0, "step": 100},
}


def fetch_dhan_expiry_list(client_id: str, access_token: str, underlying_scrip: int, underlying_seg: str) -> List[str]:
    url = "https://api.dhan.co/v2/optionchain/expirylist"
    headers = {
        "Content-Type": "application/json",
        "client-id": client_id.strip(),
        "access-token": access_token.strip(),
    }
    payload = {"UnderlyingScrip": underlying_scrip, "UnderlyingSeg": underlying_seg}
    resp = requests.post(url, headers=headers, json=payload, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    return data.get("data", []) if isinstance(data, dict) else []


def fetch_dhan_option_chain(
    client_id: str,
    access_token: str,
    underlying_scrip: int,
    underlying_seg: str,
    expiry: str,
) -> Dict:
    url = "https://api.dhan.co/v2/optionchain"
    headers = {
        "Content-Type": "application/json",
        "client-id": client_id.strip(),
        "access-token": access_token.strip(),
    }
    payload = {
        "UnderlyingScrip": underlying_scrip,
        "UnderlyingSeg": underlying_seg,
        "Expiry": expiry,
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=10)
    resp.raise_for_status()
    return resp.json()


def build_mock_chain(index_name: str, min_prem: float, max_prem: float) -> Tuple[float, Dict]:
    """Generates realistic CE & PE option chain strikes around ₹100–₹130 for off-market testing."""
    cfg = UNDERLYINGS[index_name]
    spot = cfg["spot_base"]
    step = cfg["step"]
    atm = round(spot / step) * step

    oc: Dict[str, Dict] = {}
    # Put strikes near ATM-2..ATM+4 for CE ₹100-130, and ATM-4..ATM+2 for PE ₹100-130
    for k in range(-6, 7):
        strike = atm + k * step
        ce_ltp = round(max(15.0, 118.0 - k * 14.0 + np.sin(k) * 4.0), 2)
        pe_ltp = round(max(15.0, 116.0 + k * 14.0 + np.cos(k) * 4.0), 2)

        oc[f"{strike:.6f}"] = {
            "ce": {
                "security_id": 50000 + strike,
                "last_price": ce_ltp,
                "oi": int(180000 + abs(k) * 45000),
                "volume": int(420000 - abs(k) * 35000),
                "implied_volatility": 13.8,
                "greeks": {"delta": round(max(0.15, min(0.85, 0.50 - k * 0.06)), 2)},
            },
            "pe": {
                "security_id": 70000 + strike,
                "last_price": pe_ltp,
                "oi": int(195000 + abs(k) * 40000),
                "volume": int(390000 - abs(k) * 30000),
                "implied_volatility": 14.1,
                "greeks": {"delta": round(-max(0.15, min(0.85, 0.50 + k * 0.06)), 2)},
            },
        }
    return spot, {"data": {"last_price": spot, "oc": oc}}


# ==============================================================================
# 2. STRIKE FILTER (₹100–₹130) & ENTRY SIGNAL EVALUATION
# ==============================================================================
def scan_side(
    oc_map: Dict,
    side_key: str,  # "ce" or "pe"
    min_ltp: float,
    max_ltp: float,
    min_oi: int,
    lot_size: int,
    risk_per_trade: float,
    sl_points: float,
    ref_high_store: Dict[str, float],
    triggered_store: Dict[str, bool],
) -> List[Dict]:
    rows: List[Dict] = []
    for strike_str, legs in oc_map.items():
        leg = legs.get(side_key)
        if not isinstance(leg, dict):
            continue

        ltp = float(leg.get("last_price") or 0.0)
        oi = int(leg.get("oi") or 0)
        vol = int(leg.get("volume") or 0)
        sec_id = leg.get("security_id")
        delta = ((leg.get("greeks") or {}).get("delta"))

        if not (min_ltp <= ltp <= max_ltp):
            continue
        if oi < min_oi:
            continue

        strike_val = float(strike_str)
        tag_key = f"{side_key.upper()}_{int(strike_val)}"

        # Reference breakout level: first seen/high threshold + small buffer
        if tag_key not in ref_high_store:
            ref_high_store[tag_key] = round(ltp + 1.5, 2)
        else:
            # Slowly trail reference upward only before trigger so breakout requires fresh push
            if not triggered_store.get(tag_key, False) and ltp < ref_high_store[tag_key]:
                ref_high_store[tag_key] = round(min(ref_high_store[tag_key], ltp + 1.5), 2)

        breakout_lvl = ref_high_store[tag_key]
        is_entry = ltp >= breakout_lvl
        if is_entry:
            triggered_store[tag_key] = True

        eff_sl_pts = max(1.0, sl_points)
        lots = max(1, int(round((risk_per_trade / eff_sl_pts) / lot_size)))
        qty = lots * lot_size
        sl_price = round(ltp - eff_sl_pts, 2)
        t1_price = round(ltp + eff_sl_pts * 2.0, 2)

        rows.append({
            "Side": side_key.upper(),
            "Strike": int(strike_val),
            "SecID": sec_id,
            "LTP (₹)": round(ltp, 2),
            "Trigger ≥ (₹)": breakout_lvl,
            "Signal": "🟢 BUY ENTRY" if is_entry else "🟡 WATCH",
            "SL (₹)": sl_price,
            "T1 1:2 (₹)": t1_price,
            "Lots (Qty)": f"{lots} ({qty})",
            "Delta": delta,
            "OI": oi,
            "Volume": vol,
        })

    rows.sort(key=lambda r: r["Strike"])
    return rows


# ==============================================================================
# 3. SESSION STATE & SIDEBAR CONTROLS
# ==============================================================================
if "ref_high_store" not in st.session_state:
    st.session_state.ref_high_store = {}
if "triggered_store" not in st.session_state:
    st.session_state.triggered_store = {}
if "signal_log" not in st.session_state:
    st.session_state.signal_log = []

with st.sidebar:
    st.header("🎯 Scanner Settings (Step 1: Scan Only)")
    st.caption("Auto-order execution is **OFF** while validating live signals.")

    index_choice = st.selectbox("Underlying Index", ["NIFTY", "SENSEX"], index=0)
    cfg = UNDERLYINGS[index_choice]
    lot_size = cfg["lot"]

    st.subheader("Premium Range Filter")
    min_prem = st.number_input("Min Premium (₹)", min_value=10.0, max_value=500.0, value=100.0, step=5.0)
    max_prem = st.number_input("Max Premium (₹)", min_value=10.0, max_value=500.0, value=130.0, step=5.0)
    min_oi = st.number_input("Min Open Interest (OI)", min_value=0, max_value=10000000, value=25000, step=5000)

    st.subheader("Risk Preview (Display Only)")
    risk_per_trade = st.number_input("Risk Per Trade (₹)", min_value=500.0, max_value=100000.0, value=2500.0, step=500.0)
    sl_points = st.number_input("SL Buffer (Points)", min_value=1.0, max_value=100.0, value=12.0, step=1.0)

    st.divider()
    st.subheader("DhanHQ Live Data")
    use_live_dhan = st.toggle("Use DhanHQ Live Option Chain", value=False)
    client_id = st.text_input("Dhan Client ID", value=os.getenv("DHAN_CLIENT_ID", ""), type="default")
    access_token = st.text_input("Dhan Access Token", value=os.getenv("DHAN_ACCESS_TOKEN", ""), type="password")

    expiry_input = st.text_input("Expiry Date (YYYY-MM-DD)", value="")
    if use_live_dhan and client_id and access_token and st.button("Fetch Expiry List"):
        try:
            exp_list = fetch_dhan_expiry_list(client_id, access_token, cfg["scrip"], cfg["seg"])
            st.success(f"Expiries: {', '.join(exp_list[:6])}")
        except Exception as exc:
            st.error(f"Expiry fetch failed: {exc}")

    auto_refresh = st.toggle("Auto-Refresh Live Scan", value=False)
    refresh_sec = st.slider("Refresh Interval (sec)", min_value=3, max_value=30, value=5)


# ==============================================================================
# 4. FETCH CHAIN & RUN CE + PE SCANNER
# ==============================================================================
now_ist = datetime.now(IST)
st.title("🎯 Daily CE & PE ₹100–₹130 Strike Scanner")
st.caption(
    f"Index: **{index_choice}** (Lot: **{lot_size}**) | Range: **₹{min_prem:.0f} – ₹{max_prem:.0f}** | "
    f"IST Time: **{now_ist.strftime('%d %b %Y %H:%M:%S')}** | Mode: **SCANNER ONLY (NO AUTO-TRADE)**"
)

spot_price = cfg["spot_base"]
oc_data: Dict = {}
fetch_error: str = ""

if use_live_dhan:
    if not client_id or not access_token or not expiry_input:
        fetch_error = "Enter Dhan Client ID, Access Token, and Expiry (YYYY-MM-DD) in the sidebar to pull live option chain."
    else:
        try:
            raw = fetch_dhan_option_chain(client_id, access_token, cfg["scrip"], cfg["seg"], expiry_input)
            d_obj = raw.get("data") or {}
            spot_price = float(d_obj.get("last_price") or cfg["spot_base"])
            oc_data = d_obj.get("oc") or {}
        except Exception as exc:
            fetch_error = f"Dhan Option Chain error: {exc}"
else:
    spot_price, mock_raw = build_mock_chain(index_choice, min_prem, max_prem)
    oc_data = mock_raw["data"]["oc"]

if fetch_error:
    st.warning(fetch_error)

ce_rows = scan_side(
    oc_map=oc_data,
    side_key="ce",
    min_ltp=min_prem,
    max_ltp=max_prem,
    min_oi=min_oi,
    lot_size=lot_size,
    risk_per_trade=risk_per_trade,
    sl_points=sl_points,
    ref_high_store=st.session_state.ref_high_store,
    triggered_store=st.session_state.triggered_store,
)

pe_rows = scan_side(
    oc_map=oc_data,
    side_key="pe",
    min_ltp=min_prem,
    max_ltp=max_prem,
    min_oi=min_oi,
    lot_size=lot_size,
    risk_per_trade=risk_per_trade,
    sl_points=sl_points,
    ref_high_store=st.session_state.ref_high_store,
    triggered_store=st.session_state.triggered_store,
)

# Record newly triggered signals in log
logged_keys = {item["Key"] for item in st.session_state.signal_log}
for r in ce_rows + pe_rows:
    if "BUY ENTRY" in r["Signal"]:
        k = f"{now_ist.strftime('%H:%M:%S')}_{r['Side']}_{r['Strike']}"
        if k not in logged_keys:
            st.session_state.signal_log.insert(0, {
                "Key": k,
                "Time": now_ist.strftime("%H:%M:%S"),
                "Index": index_choice,
                "Side": r["Side"],
                "Strike": r["Strike"],
                "Entry LTP": r["LTP (₹)"],
                "SL": r["SL (₹)"],
                "T1 (1:2)": r["T1 1:2 (₹)"],
                "Lots (Qty)": r["Lots (Qty)"],
            })

# ==============================================================================
# 5. DASHBOARD DISPLAY — CE SIDE, PE SIDE & ENTRY SIGNALS
# ==============================================================================
m1, m2, m3, m4 = st.columns(4)
m1.metric(f"{index_choice} Spot", f"{spot_price:,.2f}")
m2.metric("CE Strikes (₹100–₹130)", str(len(ce_rows)))
m3.metric("PE Strikes (₹100–₹130)", str(len(pe_rows)))
active_signals = sum(1 for r in (ce_rows + pe_rows) if "BUY ENTRY" in r["Signal"])
m4.metric("Live Entry Signals", str(active_signals))

col_ce, col_pe = st.columns(2)

with col_ce:
    st.subheader("📈 CE Side (₹100 – ₹130)")
    if ce_rows:
        st.dataframe(pd.DataFrame(ce_rows), use_container_width=True, hide_index=True)
    else:
        st.info("No CE strikes in the selected ₹100–₹130 range matching OI filter.")

with col_pe:
    st.subheader("📉 PE Side (₹100 – ₹130)")
    if pe_rows:
        st.dataframe(pd.DataFrame(pe_rows), use_container_width=True, hide_index=True)
    else:
        st.info("No PE strikes in the selected ₹100–₹130 range matching OI filter.")

st.divider()
st.subheader("🚨 Live Entry Signals Log (Scanner Only)")
if st.session_state.signal_log:
    log_df = pd.DataFrame(st.session_state.signal_log).drop(columns=["Key"])
    st.dataframe(log_df, use_container_width=True, hide_index=True)
else:
    st.info("Watching CE & PE strikes in ₹100–₹130. Entry signals appear here once breakout level is crossed.")

if auto_refresh:
    pytime.sleep(refresh_sec)
    st.rerun()
