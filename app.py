from datetime import datetime, time as dtime
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import streamlit as st

IST = ZoneInfo("Asia/Kolkata")

# ==============================================================================
# 1. PAGE CONFIG & CLEAN LOW-CLUTTER STYLING
# ==============================================================================
st.set_page_config(
    page_title="YELLOW CANDLE (2M ONLY) — T1 to T10 Dashboard",
    page_icon="🕯️",
    layout="wide",
)

st.markdown(
    """
    <style>
        .block-container {padding-top: 1.2rem; padding-bottom: 1.5rem;}
        .yc-card {
            border: 1px solid #2b313e;
            border-radius: 10px;
            padding: 14px 16px;
            background: #121620;
            margin-bottom: 12px;
        }
        .badge-ok {
            background: #133824; color: #4ade80;
            padding: 2px 8px; border-radius: 999px; font-size: 0.78rem; font-weight: 600;
        }
        .badge-wait {
            background: #332912; color: #facc15;
            padding: 2px 8px; border-radius: 999px; font-size: 0.78rem; font-weight: 600;
        }
        .badge-off {
            background: #2a181d; color: #f87171;
            padding: 2px 8px; border-radius: 999px; font-size: 0.78rem; font-weight: 600;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


# ==============================================================================
# 2. HELPERS: LOT SIZE, 2-MINUTE CANDLE GATE & YELLOW CANDLE FILTER
# ==============================================================================
def get_lot_size(instrument_mode: str, symbol: str) -> Tuple[str, int]:
    sym = symbol.upper()
    if instrument_mode == "Sensex":
        return "SENSEX (manual)", 20
    if instrument_mode == "Nifty":
        return "NIFTY (manual)", 65
    if "SENSEX" in sym or "BSX" in sym:
        return "SENSEX", 20
    if "NIFTY" in sym and not any(k in sym for k in ["BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT"]):
        return "NIFTY", 65
    return "NIFTY (default)", 65


def validate_two_minute_bars(df: pd.DataFrame, timeframe_label: str) -> Tuple[bool, str]:
    """Strictly requires 2-minute (120s) candles for the Yellow Candle strategy."""
    tf_norm = timeframe_label.strip().lower().replace(" ", "")
    label_is_2m = tf_norm in {"2", "2m", "2min", "2mins", "2minute", "2minutes"}

    if not label_is_2m:
        return False, f"Blocked: Selected timeframe is '{timeframe_label}' (Yellow Candle requires 2min only)"

    if df is None or len(df) < 2 or "timestamp" not in df.columns:
        return True, "2-Min Mode Active (awaiting multi-bar timestamps)"

    ts = pd.to_datetime(df["timestamp"])
    deltas_sec = ts.diff().dropna().dt.total_seconds()
    if len(deltas_sec) == 0:
        return True, "2-Min Mode Active"

    median_sec = float(deltas_sec.median())
    if 115.0 <= median_sec <= 125.0:
        return True, f"2-Min Confirmed ({int(median_sec)}s bars)"
    return False, f"Blocked: Data bar spacing is {int(median_sec)}s (Yellow Candle requires 120s / 2min bars)"


def in_session(ts_ist: datetime, start_t: dtime = dtime(9, 15), end_t: dtime = dtime(15, 30)) -> bool:
    t = ts_ist.time()
    return start_t <= t <= end_t


def check_yellow_candle(o: float, h: float, l: float, c: float, max_range_pct: float) -> Tuple[bool, float]:
    """First one-sided wick candle with range <= max_range_pct of high."""
    if h <= l or h <= 0:
        return False, 0.0
    range_pct = ((h - l) / h) * 100.0
    has_upper_wick = h > max(o, c)
    has_lower_wick = l < min(o, c)
    one_sided_wick = not (has_upper_wick and has_lower_wick)
    within_max_size = range_pct <= max_range_pct
    return (one_sided_wick and within_max_size), range_pct


# ==============================================================================
# 3. YELLOW CANDLE (2M ONLY) ENGINE — ENTRY, SL & TARGETS T1 TO T10
# ==============================================================================
def run_yellow_candle_only(
    df: pd.DataFrame,
    is_2m_valid: bool,
    lot_size: int,
    risk_amount: float,
    max_range_pct: float = 10.0,
    step_one_target_at_a_time: bool = True,
) -> Dict:
    """
    Targets T1..T10 map to R multiples 2R..11R above Entry (Yellow Candle High):
      T1 = +2R, T2 = +3R, ..., T10 = +11R
    """
    events: List[Dict] = []
    all_10_targets: List[Dict] = []

    if not is_2m_valid:
        return {
            "status": "BLOCKED (2MIN CANDLE ONLY)",
            "found": False,
            "candle_time": None,
            "range_pct": None,
            "entry": None,
            "sl": None,
            "risk_pts": None,
            "lots": 0,
            "qty": 0,
            "actual_risk": 0.0,
            "buy_value": 0.0,
            "trade_open": False,
            "entries": 0,
            "highest_t": 0,
            "sl_hits": 0,
            "net_pnl": 0.0,
            "all_targets": all_10_targets,
            "displayed_targets": all_10_targets,
            "events": events,
        }

    if df is None or df.empty:
        return {
            "status": "WAITING FOR 2M CANDLES",
            "found": False,
            "candle_time": None,
            "range_pct": None,
            "entry": None,
            "sl": None,
            "risk_pts": None,
            "lots": 0,
            "qty": 0,
            "actual_risk": 0.0,
            "buy_value": 0.0,
            "trade_open": False,
            "entries": 0,
            "highest_t": 0,
            "sl_hits": 0,
            "net_pnl": 0.0,
            "all_targets": all_10_targets,
            "displayed_targets": all_10_targets,
            "events": events,
        }

    current_day = None
    selected = False
    candle_time_str: Optional[str] = None
    selected_range_pct: Optional[float] = None
    entry_price: Optional[float] = None
    sl_price: Optional[float] = None
    risk_pts = 0.0
    lots = 0
    qty = 0
    actual_risk = 0.0
    buy_value = 0.0

    trade_open = False
    armed = True
    entry_count = 0
    highest_hit_t = 0  # 0..10 (T1..T10)
    sl_hit_count = 0
    net_pnl = 0.0

    for _, row in df.iterrows():
        ts = pd.to_datetime(row["timestamp"])
        ts_ist = ts.tz_convert(IST) if ts.tzinfo else ts.replace(tzinfo=IST)
        day_key = ts_ist.date()

        if current_day != day_key:
            current_day = day_key
            selected = False
            candle_time_str = None
            selected_range_pct = None
            entry_price = None
            sl_price = None
            risk_pts = 0.0
            lots = 0
            qty = 0
            actual_risk = 0.0
            buy_value = 0.0
            trade_open = False
            armed = True
            entry_count = 0
            highest_hit_t = 0

        if not in_session(ts_ist):
            continue

        o = float(row["open"])
        h = float(row["high"])
        l = float(row["low"])
        c = float(row["close"])

        # 1. Select first valid Yellow Candle on 2m bars
        if not selected:
            is_yc, rng_pct = check_yellow_candle(o, h, l, c, max_range_pct=max_range_pct)
            if is_yc and (h - l) > 0:
                selected = True
                candle_time_str = ts_ist.strftime("%H:%M")
                selected_range_pct = rng_pct
                entry_price = h
                sl_price = l
                risk_pts = entry_price - sl_price
                lots = max(1, int(np.floor((risk_amount / risk_pts) / lot_size + 0.5)))
                qty = lots * lot_size
                actual_risk = qty * risk_pts
                buy_value = qty * entry_price
                armed = True

                events.append({
                    "time": candle_time_str,
                    "type": "YELLOW CANDLE",
                    "price": round(entry_price, 2),
                    "pnl": 0.0,
                    "details": f"Range {rng_pct:.2f}% (<= {max_range_pct:.1f}%) | Entry {entry_price:.2f} | SL {sl_price:.2f} | Qty {qty}",
                })
            continue

        # 2. Trigger breakout above Yellow Candle High
        if not trade_open and armed and h > entry_price:
            trade_open = True
            armed = False
            entry_count += 1
            events.append({
                "time": ts_ist.strftime("%H:%M"),
                "type": "BUY BREAKOUT",
                "price": round(entry_price, 2),
                "pnl": 0.0,
                "details": f"Entry #{entry_count} triggered above {entry_price:.2f} | SL {sl_price:.2f}",
            })

        # 3. Track Targets T1..T10 and Stop Loss
        if trade_open:
            for t_idx in range(1, 11):
                r_mult = t_idx + 1  # T1=2R ... T10=11R
                tgt_px = entry_price + r_mult * risk_pts
                if h >= tgt_px and t_idx > highest_hit_t:
                    highest_hit_t = t_idx
                    step_profit = qty * risk_pts
                    net_pnl += step_profit
                    events.append({
                        "time": ts_ist.strftime("%H:%M"),
                        "type": f"T{t_idx} HIT ({r_mult}R)",
                        "price": round(tgt_px, 2),
                        "pnl": round(step_profit, 2),
                        "details": f"Target T{t_idx} reached (+₹{step_profit:,.0f})",
                    })

            if l < sl_price:
                sl_hit_count += 1
                net_pnl -= actual_risk
                trade_open = False
                armed = False
                events.append({
                    "time": ts_ist.strftime("%H:%M"),
                    "type": "SL HIT",
                    "price": round(sl_price, 2),
                    "pnl": round(-actual_risk, 2),
                    "details": f"Stopped below Yellow Candle Low (-₹{actual_risk:,.0f})",
                })
        elif not armed and l < entry_price:
            armed = True

    # Build T1..T10 table
    if selected and risk_pts > 0 and entry_price is not None:
        for t_idx in range(1, 11):
            r_mult = t_idx + 1
            tgt_px = entry_price + r_mult * risk_pts
            cum_profit = qty * (tgt_px - entry_price)
            is_hit = t_idx <= highest_hit_t
            is_next = t_idx == min(10, highest_hit_t + 1)
            all_10_targets.append({
                "Target": f"T{t_idx}",
                "R-Multiple": f"{r_mult}R",
                "Target Price": round(tgt_px, 2),
                "Pts Above Entry": round(tgt_px - entry_price, 2),
                "Profit (₹)": round(cum_profit, 2),
                "Status": "HIT" if is_hit else ("NEXT TARGET" if is_next else "PENDING"),
            })

    if step_one_target_at_a_time and all_10_targets:
        next_t_num = min(10, highest_hit_t + 1)
        displayed_targets = [row for row in all_10_targets if row["Target"] == f"T{next_t_num}"]
    else:
        displayed_targets = all_10_targets

    if not selected:
        status_txt = "SCANNING 2M FOR YELLOW CANDLE"
    elif highest_hit_t == 10:
        status_txt = "ALL 10 TARGETS (T1–T10) HIT"
    elif trade_open:
        status_txt = f"ACTIVE TRADE — Watching T{min(10, highest_hit_t + 1)}"
    else:
        status_txt = f"YELLOW CANDLE READY ({candle_time_str})"

    return {
        "status": status_txt,
        "found": selected,
        "candle_time": candle_time_str,
        "range_pct": selected_range_pct,
        "entry": entry_price,
        "sl": sl_price,
        "risk_pts": risk_pts if selected else None,
        "lots": lots,
        "qty": qty,
        "actual_risk": actual_risk,
        "buy_value": buy_value,
        "trade_open": trade_open,
        "entries": entry_count,
        "highest_t": highest_hit_t,
        "sl_hits": sl_hit_count,
        "net_pnl": net_pnl,
        "all_targets": all_10_targets,
        "displayed_targets": displayed_targets,
        "events": events,
    }


# ==============================================================================
# 4. SAMPLE 2-MINUTE DATA GENERATOR
# ==============================================================================
def build_sample_2m_candles(symbol: str, seed: int = 101) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    today_ist = datetime.now(IST).date()
    start_dt = datetime.combine(today_ist, dtime(9, 15), tzinfo=IST)
    idx_2m = pd.date_range(start=start_dt, periods=120, freq="2min")

    price = 24600.0 if "NIFTY" in symbol.upper() else 81000.0
    rows = []

    for i, ts in enumerate(idx_2m):
        o = price
        if i == 2:
            # Valid 2m Yellow Candle: bullish body, lower wick only, ~2.2% range
            l = o * 0.978
            c = o + abs(rng.normal(8.0, 2.0))
            h = c
        else:
            step = rng.normal(3.5, 10.0)
            c = max(10.0, o + step)
            h = max(o, c) + abs(rng.normal(5.0, 3.0))
            l = min(o, c) - abs(rng.normal(4.0, 2.5))

        price = c
        rows.append({
            "timestamp": ts,
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(l, 2),
            "close": round(c, 2),
        })

    return pd.DataFrame(rows)


# ==============================================================================
# 5. SIDEBAR CONTROLS
# ==============================================================================
with st.sidebar:
    st.header("🕯️ Yellow Candle (2M) Settings")
    symbol = st.text_input("Symbol", value="NIFTY50")
    inst_mode = st.selectbox("Instrument", ["Auto (by chart symbol)", "Nifty", "Sensex"], index=0)
    inst_label, lot_size = get_lot_size(inst_mode, symbol)
    st.caption(f"Instrument: **{inst_label}** | Lot Size: **{lot_size}**")

    timeframe_sel = st.selectbox(
        "Candle Timeframe",
        ["2min", "1min", "3min", "5min", "15min"],
        index=0,
        help="Yellow Candle runs ONLY on 2min candles.",
    )

    st.divider()
    risk_amount = st.number_input("Risk Amount (₹)", min_value=500.0, max_value=200000.0, value=2500.0, step=500.0)
    max_range_pct = st.number_input("Max Yellow Candle Size %", min_value=0.5, max_value=25.0, value=10.0, step=0.5)
    step_one_target = st.toggle("Step 1 Target at a Time (Off = Show All T1–T10)", value=False)
    show_all_10_table = st.toggle("Always Show Full T1–T10 Table", value=True)

    uploaded_csv = st.file_uploader("Upload 2-Min OHLC CSV (optional)", type=["csv"])

if uploaded_csv is not None:
    df = pd.read_csv(uploaded_csv)
    if "timestamp" not in df.columns and "date" in df.columns:
        df["timestamp"] = df["date"]
    df["timestamp"] = pd.to_datetime(df["timestamp"])
else:
    df = build_sample_2m_candles(symbol)

is_2m_valid, tf_status_msg = validate_two_minute_bars(df, timeframe_sel)

res = run_yellow_candle_only(
    df=df,
    is_2m_valid=is_2m_valid,
    lot_size=lot_size,
    risk_amount=risk_amount,
    max_range_pct=max_range_pct,
    step_one_target_at_a_time=step_one_target,
)

# ==============================================================================
# 6. MAIN DASHBOARD — ENTRY, SL & TARGETS T1 TO T10
# ==============================================================================
st.title("🕯️ YELLOW CANDLE Strategy (2-Minute Candles Only)")
badge_html = (
    '<span class="badge-ok">2M CANDLE ONLY — ACTIVE</span>'
    if is_2m_valid
    else '<span class="badge-off">NOT 2M — BLOCKED</span>'
)
st.markdown(f"**Status:** `{res['status']}` &nbsp; {badge_html}", unsafe_allow_html=True)
st.caption(f"Symbol: **{symbol}** | {tf_status_msg} | Session: **09:15–15:30 IST**")

if not is_2m_valid:
    st.warning(
        "Yellow Candle strategy is strictly restricted to **2-minute (`2min`)** candles. "
        "Switch **Candle Timeframe** in the sidebar to **`2min`** (and use 2-minute OHLC bars) to run it."
    )

# Entry, SL, Risk & P&L Metrics
m1, m2, m3, m4, m5, m6 = st.columns(6)
m1.metric("Yellow Candle", res["candle_time"] if res["found"] else "Not Found")
m2.metric("Entry (High)", f"{res['entry']:.2f}" if res["entry"] is not None else "—")
m3.metric("Stop Loss (Low)", f"{res['sl']:.2f}" if res["sl"] is not None else "—")
m4.metric("Qty (Lots)", f"{res['qty']} ({res['lots']}L)" if res["qty"] > 0 else "—")
m5.metric("Highest Target", f"T{res['highest_t']}" if res["highest_t"] > 0 else "None")
m6.metric("Net P&L", f"₹{res['net_pnl']:,.0f}")

st.divider()

# Active Setup & Targets T1..T10
left_col, right_col = st.columns([1.1, 1.9])

with left_col:
    st.markdown('<div class="yc-card"><h4>📌 Setup Levels</h4>', unsafe_allow_html=True)
    if res["found"]:
        st.write(f"- **Yellow Candle Time:** `{res['candle_time']}` (`2min`)")
        st.write(f"- **Candle Range %:** `{res['range_pct']:.2f}%` (Limit: `<= {max_range_pct:.1f}%`)")
        st.write(f"- **Entry Price:** `{res['entry']:.2f}`")
        st.write(f"- **Stop Loss Price:** `{res['sl']:.2f}`")
        st.write(f"- **Risk / Point:** `{res['risk_pts']:.2f}`")
        st.write(f"- **Actual SL Risk:** `₹{res['actual_risk']:,.0f}`")
        st.write(f"- **Position Value:** `₹{res['buy_value']:,.0f}`")
    else:
        st.info("No qualifying 2-minute Yellow Candle found yet.")
    st.markdown("</div>", unsafe_allow_html=True)

with right_col:
    st.subheader("🎯 Targets T1 to T10")
    table_rows = res["all_targets"] if show_all_10_table else res["displayed_targets"]
    if table_rows:
        st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)
    else:
        st.info("Targets T1 through T10 will appear once a 2-minute Yellow Candle is selected.")

# Event Log & Recent Candles
st.divider()
st.subheader("📋 Yellow Candle (2M) Signal Log")
if res["events"]:
    st.dataframe(pd.DataFrame(res["events"]), use_container_width=True, hide_index=True)
else:
    st.info("No Yellow Candle events recorded yet.")

with st.expander("Recent 2-Minute OHLC Candles"):
    st.dataframe(df.tail(25), use_container_width=True, hide_index=True)
