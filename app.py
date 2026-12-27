import os
import time as pytime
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
    page_title="LEO QUANTA + YELLOW CANDLE (2M) Dashboard",
    page_icon="⚡",
    layout="wide",
)

st.markdown(
    """
    <style>
        .block-container {padding-top: 1.2rem; padding-bottom: 1.5rem;}
        .strat-card {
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
# 2. HELPERS: INSTRUMENT LOT SIZE & 2-MINUTE CANDLE DETECTION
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


def is_two_minute_candle(df: pd.DataFrame, timeframe_label: str) -> Tuple[bool, str]:
    """Enforces Yellow Candle strategy strictly on 2-minute candles."""
    tf_norm = timeframe_label.strip().lower().replace(" ", "")
    label_is_2m = tf_norm in {"2", "2m", "2min", "2mins", "2minute", "2minutes"}

    if df is None or len(df) < 2 or "timestamp" not in df.columns:
        return label_is_2m, f"TF={timeframe_label} (no bar delta yet)"

    ts = pd.to_datetime(df["timestamp"])
    deltas_sec = ts.diff().dropna().dt.total_seconds()
    if len(deltas_sec) == 0:
        return label_is_2m, f"TF={timeframe_label}"

    median_sec = float(deltas_sec.median())
    bar_is_2m = 115.0 <= median_sec <= 125.0
    if label_is_2m and bar_is_2m:
        return True, "2-Min Confirmed (120s)"
    if bar_is_2m and not label_is_2m:
        return True, f"2-Min Data Detected ({int(median_sec)}s)"
    return False, f"Blocked: {int(median_sec)}s bar (Requires 2m / 120s)"


def in_market_session(ts_ist: datetime, start_t: dtime = dtime(9, 15), end_t: dtime = dtime(15, 30)) -> bool:
    t = ts_ist.time()
    return start_t <= t <= end_t


def is_valid_hammer(o: float, h: float, l: float, c: float, wick_mult: float = 0.0, up_wick_max: float = 0.5, max_body_rat: float = 0.9) -> bool:
    rng = h - l
    if rng <= 0:
        return False
    body = abs(c - o)
    body_adj = max(body, 0.05)
    low_wick = (o - l) if c > o else (c - l)
    up_wick = (h - c) if c > o else (h - o)
    zero_tip = up_wick <= (up_wick_max * body_adj)
    return (low_wick >= wick_mult * body_adj) and zero_tip and (body <= max_body_rat * rng)


def is_valid_yellow_candle(o: float, h: float, l: float, c: float, max_range_pct: float = 10.0) -> Tuple[bool, float]:
    """One-sided wick candle with range <= max_range_pct of high."""
    if h <= l or h <= 0:
        return False, 0.0
    range_pct = ((h - l) / h) * 100.0
    has_upper_wick = h > max(o, c)
    has_lower_wick = l < min(o, c)
    one_sided_ok = not (has_upper_wick and has_lower_wick)
    size_ok = range_pct <= max_range_pct
    return (one_sided_ok and size_ok), range_pct


# ==============================================================================
# 3. STRATEGY 1 ENGINE: LEO QUANTA (NO COOLDOWN WHEN NO ENTRY FORMED)
# ==============================================================================
def run_leo_quanta_strategy(
    df: pd.DataFrame,
    lot_size: int,
    risk_per_trade: float,
    target_amount: float,
    max_sl_pct: float,
    max_wait_candles: int = 4,
    require_green_breakout: bool = True,
    cooldown_bars_after_target: int = 5,
) -> Dict:
    events: List[Dict] = []
    if df is None or df.empty:
        return {
            "status": "IDLE",
            "active_trade": None,
            "entries": 0,
            "targets": 0,
            "sl_hits": 0,
            "net_pnl": 0.0,
            "events": events,
            "day_low": None,
        }

    day_low: Optional[float] = None
    low_bar_high: Optional[float] = None
    low_bar_idx: Optional[int] = None
    confirmed_cycle = False
    bar_counter = 0
    current_day = None

    entry_count = 0
    target_count = 0
    sl_count = 0
    net_pnl = 0.0
    cooldown_counter = 0

    active_trade: Optional[Dict] = None

    for idx, row in df.iterrows():
        ts = pd.to_datetime(row["timestamp"])
        ts_ist = ts.tz_convert(IST) if ts.tzinfo else ts.replace(tzinfo=IST)
        day_key = ts_ist.date()

        if current_day != day_key:
            current_day = day_key
            day_low = None
            low_bar_high = None
            low_bar_idx = None
            confirmed_cycle = False
            bar_counter = 0
            cooldown_counter = 0
            active_trade = None
        else:
            bar_counter += 1

        if not in_market_session(ts_ist):
            continue

        o = float(row["open"])
        h = float(row["high"])
        l = float(row["low"])
        c = float(row["close"])

        # Cooldown only ticks down if a real entry happened
        if entry_count > 0 and cooldown_counter > 0:
            cooldown_counter -= 1
        elif entry_count == 0:
            cooldown_counter = 0

        # Manage active trade
        if active_trade is not None:
            if h >= active_trade["target"]:
                target_count += 1
                pnl = active_trade["profit"]
                net_pnl += pnl
                cooldown_counter = cooldown_bars_after_target
                events.append({
                    "time": ts_ist.strftime("%H:%M"),
                    "strategy": "LEO Quanta",
                    "type": "TARGET HIT",
                    "price": round(active_trade["target"], 2),
                    "pnl": round(pnl, 2),
                    "note": f"Target reached (+₹{pnl:,.0f})",
                })
                active_trade = None
            elif l < active_trade["sl"]:
                sl_count += 1
                loss = active_trade["risk"]
                net_pnl -= loss
                cooldown_counter = 0
                events.append({
                    "time": ts_ist.strftime("%H:%M"),
                    "strategy": "LEO Quanta",
                    "type": "SL HIT",
                    "price": round(active_trade["sl"], 2),
                    "pnl": round(-loss, 2),
                    "note": f"SL triggered (-₹{loss:,.0f})",
                })
                active_trade = None
                # Reset low tracker if new day low made
                if day_low is None or l < day_low:
                    day_low = l
                    low_bar_high = h
                    low_bar_idx = idx
                    confirmed_cycle = False
                else:
                    confirmed_cycle = True
                    low_bar_high = None

        # Track Day Low when no trade is active
        if active_trade is None and (day_low is None or l < day_low):
            day_low = l
            low_bar_high = h
            low_bar_idx = idx
            confirmed_cycle = False

        # Breakout trigger window (2nd to 5th candle after Day Low)
        bars_since_low = (idx - low_bar_idx) if low_bar_idx is not None else 0
        green_ok = (not require_green_breakout) or (c > o)
        no_cooldown = (entry_count == 0) or (cooldown_counter == 0)

        if (
            active_trade is None
            and not confirmed_cycle
            and day_low is not None
            and low_bar_high is not None
            and 1 <= bars_since_low <= max_wait_candles
            and no_cooldown
        ):
            if l >= day_low and h > low_bar_high and green_ok:
                entry_price = h
                sl_pct = ((entry_price - day_low) / entry_price) * 100.0 if entry_price > 0 else 0.0
                sl_price = entry_price * (1.0 - max_sl_pct / 100.0) if sl_pct > max_sl_pct else day_low
                risk_pts = entry_price - sl_price

                if risk_pts > 0:
                    lots = max(1, int(round((risk_per_trade / risk_pts) / lot_size)))
                    qty = lots * lot_size
                    actual_risk = risk_pts * qty
                    target_price = entry_price + (target_amount / qty)
                    pot_profit = (target_price - entry_price) * qty

                    confirmed_cycle = True
                    entry_count += 1
                    active_trade = {
                        "entry": entry_price,
                        "sl": sl_price,
                        "target": target_price,
                        "qty": qty,
                        "lots": lots,
                        "risk": actual_risk,
                        "profit": pot_profit,
                        "hammer": is_valid_hammer(o, h, l, c),
                    }
                    events.append({
                        "time": ts_ist.strftime("%H:%M"),
                        "strategy": "LEO Quanta",
                        "type": "BUY ENTRY",
                        "price": round(entry_price, 2),
                        "pnl": 0.0,
                        "note": f"Qty {qty} ({lots}L) | SL {sl_price:.2f} | Tgt {target_price:.2f}",
                    })

        # Window expired without entry -> hide cleanly, NO cooling period
        if (
            active_trade is None
            and not confirmed_cycle
            and day_low is not None
            and bars_since_low >= max_wait_candles
        ):
            confirmed_cycle = True
            low_bar_high = None
            if entry_count == 0:
                cooldown_counter = 0

    status = "IN TRADE" if active_trade is not None else ("NO ENTRY (NO COOLDOWN)" if entry_count == 0 else "READY / WAITING")
    return {
        "status": status,
        "active_trade": active_trade,
        "entries": entry_count,
        "targets": target_count,
        "sl_hits": sl_count,
        "net_pnl": net_pnl,
        "events": events,
        "day_low": day_low,
    }


# ==============================================================================
# 4. STRATEGY 2 ENGINE: YELLOW CANDLE (STRICTLY 2-MINUTE CANDLES ONLY)
# ==============================================================================
def run_yellow_candle_2m_strategy(
    df: pd.DataFrame,
    is_2m_timeframe: bool,
    lot_size: int,
    risk_amount: float,
    max_range_pct: float = 10.0,
    step_one_target_at_a_time: bool = True,
) -> Dict:
    events: List[Dict] = []
    if not is_2m_timeframe:
        return {
            "status": "BLOCKED (NOT 2M CANDLE)",
            "yellow_candle_found": False,
            "yellow_bar_time": None,
            "entry": None,
            "sl": None,
            "visible_targets": [],
            "trade_open": False,
            "entries": 0,
            "targets_hit": 0,
            "sl_hits": 0,
            "net_pnl": 0.0,
            "events": events,
        }

    if df is None or df.empty:
        return {
            "status": "WAITING 2M DATA",
            "yellow_candle_found": False,
            "yellow_bar_time": None,
            "entry": None,
            "sl": None,
            "visible_targets": [],
            "trade_open": False,
            "entries": 0,
            "targets_hit": 0,
            "sl_hits": 0,
            "net_pnl": 0.0,
            "events": events,
        }

    current_day = None
    selected = False
    yellow_time_str: Optional[str] = None
    entry_lvl: Optional[float] = None
    sl_lvl: Optional[float] = None
    risk_dist = 0.0
    qty = 0
    actual_risk = 0.0

    trade_open = False
    armed = True
    entry_total = 0
    highest_hit_r = 0
    targets_hit_total = 0
    sl_hit_total = 0
    net_pnl = 0.0

    for _, row in df.iterrows():
        ts = pd.to_datetime(row["timestamp"])
        ts_ist = ts.tz_convert(IST) if ts.tzinfo else ts.replace(tzinfo=IST)
        day_key = ts_ist.date()

        if current_day != day_key:
            current_day = day_key
            selected = False
            yellow_time_str = None
            entry_lvl = None
            sl_lvl = None
            risk_dist = 0.0
            qty = 0
            actual_risk = 0.0
            trade_open = False
            armed = True
            entry_total = 0
            highest_hit_r = 0

        if not in_market_session(ts_ist):
            continue

        o = float(row["open"])
        h = float(row["high"])
        l = float(row["low"])
        c = float(row["close"])

        # Step 1: Find first valid Yellow Candle in 2m session
        if not selected:
            ok_yc, rng_pct = is_valid_yellow_candle(o, h, l, c, max_range_pct=max_range_pct)
            if ok_yc and (h - l) > 0:
                selected = True
                yellow_time_str = ts_ist.strftime("%H:%M")
                entry_lvl = h
                sl_lvl = l
                risk_dist = entry_lvl - sl_lvl
                lots = max(1, int(np.floor((risk_amount / risk_dist) / lot_size + 0.5)))
                qty = lots * lot_size
                actual_risk = qty * risk_dist
                armed = True
                events.append({
                    "time": yellow_time_str,
                    "strategy": "Yellow Candle (2M)",
                    "type": "YELLOW CANDLE",
                    "price": round(entry_lvl, 2),
                    "pnl": 0.0,
                    "note": f"Range {rng_pct:.2f}% (<= {max_range_pct}%) | Entry {entry_lvl:.2f} | SL {sl_lvl:.2f}",
                })
            continue

        # Step 2: Breakout & multi-entry / stepping target tracking after Yellow Candle
        if not trade_open and armed and h > entry_lvl:
            trade_open = True
            armed = False
            entry_total += 1
            events.append({
                "time": ts_ist.strftime("%H:%M"),
                "strategy": "Yellow Candle (2M)",
                "type": "BUY BREAKOUT",
                "price": round(entry_lvl, 2),
                "pnl": 0.0,
                "note": f"Entry #{entry_total} triggered | Qty {qty} | SL {sl_lvl:.2f}",
            })

        if trade_open:
            for r_mult in range(2, 11):
                tgt_price = entry_lvl + r_mult * risk_dist
                if h >= tgt_price and r_mult > highest_hit_r:
                    highest_hit_r = r_mult
                    targets_hit_total += 1
                    step_profit = qty * risk_dist
                    net_pnl += step_profit
                    events.append({
                        "time": ts_ist.strftime("%H:%M"),
                        "strategy": "Yellow Candle (2M)",
                        "type": f"T{r_mult - 1} ({r_mult}R) HIT",
                        "price": round(tgt_price, 2),
                        "pnl": round(step_profit, 2),
                        "note": f"+₹{step_profit:,.0f} booked",
                    })

            if l < sl_lvl:
                sl_hit_total += 1
                net_pnl -= actual_risk
                trade_open = False
                armed = False
                events.append({
                    "time": ts_ist.strftime("%H:%M"),
                    "strategy": "Yellow Candle (2M)",
                    "type": "SL HIT",
                    "price": round(sl_lvl, 2),
                    "pnl": round(-actual_risk, 2),
                    "note": f"SL hit (-₹{actual_risk:,.0f})",
                })
        elif not armed and l < entry_lvl:
            armed = True

    visible_targets: List[Dict] = []
    if selected and risk_dist > 0:
        next_r = max(2, highest_hit_r + 1)
        for r_mult in range(2, 11):
            show_it = (r_mult == next_r) if step_one_target_at_a_time else True
            if show_it:
                t_px = entry_lvl + r_mult * risk_dist
                t_prof = qty * (t_px - entry_lvl)
                visible_targets.append({
                    "label": f"T{r_mult - 1} ({r_mult}R)",
                    "price": round(t_px, 2),
                    "profit": round(t_prof, 2),
                })

    if not selected:
        yc_status = "SCANNING 2M FOR YELLOW CANDLE"
    elif trade_open:
        yc_status = f"ACTIVE TRADE (Next: T{max(1, highest_hit_r)})"
    else:
        yc_status = f"YELLOW CANDLE ARMED ({yellow_time_str})"

    return {
        "status": yc_status,
        "yellow_candle_found": selected,
        "yellow_bar_time": yellow_time_str,
        "entry": entry_lvl,
        "sl": sl_lvl,
        "visible_targets": visible_targets,
        "trade_open": trade_open,
        "entries": entry_total,
        "targets_hit": targets_hit_total,
        "sl_hits": sl_hit_total,
        "net_pnl": net_pnl,
        "events": events,
    }


# ==============================================================================
# 5. DATA LOADER (SAMPLE / DEMO 2M OR LIVE SESSION FEED)
# ==============================================================================
def build_sample_2m_data(symbol: str, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    today_ist = datetime.now(IST).date()
    start_dt = datetime.combine(today_ist, dtime(9, 15), tzinfo=IST)
    times = pd.date_range(start=start_dt, periods=90, freq="2min")

    base = 24650.0 if "NIFTY" in symbol.upper() else 81200.0
    price = base
    rows = []

    for i, ts in enumerate(times):
        drift = rng.normal(0.6, 8.0)
        # Create a clean one-sided wick Yellow Candle around bar 3 with ~2.5% range
        if i == 3:
            o = price
            l = o * 0.978
            c = o + abs(rng.normal(6.0, 2.0))
            h = max(o, c)
        else:
            o = price
            step = rng.normal(2.5, 11.0)
            c = max(10.0, o + step)
            h = max(o, c) + abs(rng.normal(4.0, 3.0))
            l = min(o, c) - abs(rng.normal(4.0, 3.0))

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
# 6. SIDEBAR CONTROLS
# ==============================================================================
with st.sidebar:
    st.header("⚙️ Dashboard & Strategy Controls")
    symbol = st.text_input("Symbol", value="NIFTY50")
    inst_mode = st.selectbox("Instrument Lot Mode", ["Auto (by chart symbol)", "Nifty", "Sensex"], index=0)
    inst_label, lot_size = get_lot_size(inst_mode, symbol)
    st.caption(f"Active Lot Size: **{lot_size}** ({inst_label})")

    timeframe_sel = st.selectbox(
        "Candle Timeframe",
        ["2min", "1min", "3min", "5min", "15min"],
        index=0,
        help="Yellow Candle strategy executes strictly on 2min candles.",
    )

    st.divider()
    st.subheader("Strategy Switches")
    run_leo = st.toggle("Enable LEO Quanta", value=True)
    run_yc = st.toggle("Enable Yellow Candle (2M Only)", value=True)

    st.divider()
    st.subheader("Risk & Parameters")
    risk_per_trade = st.number_input("Risk Per Trade (₹)", min_value=500.0, max_value=100000.0, value=2500.0, step=500.0)
    target_amount = st.number_input("LEO Target Profit (₹)", min_value=1000.0, max_value=200000.0, value=10000.0, step=1000.0)
    max_sl_pct = st.number_input("Max SL %", min_value=0.5, max_value=25.0, value=10.0, step=0.5)
    yc_max_range_pct = st.number_input("Yellow Candle Max Range %", min_value=1.0, max_value=25.0, value=10.0, step=0.5)
    yc_step_one_target = st.toggle("Yellow Candle Step 1 Target at a Time", value=True)

    uploaded_csv = st.file_uploader("Upload OHLC CSV (optional)", type=["csv"])

# Load DataFrame
if uploaded_csv is not None:
    df = pd.read_csv(uploaded_csv)
    if "timestamp" not in df.columns and "date" in df.columns:
        df["timestamp"] = df["date"]
    df["timestamp"] = pd.to_datetime(df["timestamp"])
else:
    df = build_sample_2m_data(symbol)

is_2m_ok, tf_reason = is_two_minute_candle(df, timeframe_sel)

# Run Active Strategies
leo_res = (
    run_leo_quanta_strategy(
        df=df,
        lot_size=lot_size,
        risk_per_trade=risk_per_trade,
        target_amount=target_amount,
        max_sl_pct=max_sl_pct,
    )
    if run_leo
    else {
        "status": "DISABLED",
        "active_trade": None,
        "entries": 0,
        "targets": 0,
        "sl_hits": 0,
        "net_pnl": 0.0,
        "events": [],
        "day_low": None,
    }
)

yc_res = (
    run_yellow_candle_2m_strategy(
        df=df,
        is_2m_timeframe=is_2m_ok,
        lot_size=lot_size,
        risk_amount=risk_per_trade,
        max_range_pct=yc_max_range_pct,
        step_one_target_at_a_time=yc_step_one_target,
    )
    if run_yc
    else {
        "status": "DISABLED",
        "yellow_candle_found": False,
        "yellow_bar_time": None,
        "entry": None,
        "sl": None,
        "visible_targets": [],
        "trade_open": False,
        "entries": 0,
        "targets_hit": 0,
        "sl_hits": 0,
        "net_pnl": 0.0,
        "events": [],
    }
)

# ==============================================================================
# 7. TOP COMBINED SUMMARY BAR
# ==============================================================================
st.title("⚡ LEO QUANTA + 🕯️ YELLOW CANDLE (2M) Dashboard")
st.caption(f"Symbol: **{symbol}** | Instrument: **{inst_label}** (Lot: **{lot_size}**) | Candle Gate: **{tf_reason}**")

total_entries = leo_res["entries"] + yc_res["entries"]
combined_pnl = leo_res["net_pnl"] + yc_res["net_pnl"]

k1, k2, k3, k4 = st.columns(4)
k1.metric("Combined Net P&L", f"₹{combined_pnl:,.0f}")
k2.metric("Total Entries (Both)", str(total_entries))
k3.metric("LEO Quanta P&L", f"₹{leo_res['net_pnl']:,.0f}", delta=f"{leo_res['entries']} entries")
k4.metric("Yellow Candle (2M) P&L", f"₹{yc_res['net_pnl']:,.0f}", delta=f"{yc_res['entries']} entries")

st.divider()

# ==============================================================================
# 8. DUAL STRATEGY CARDS (BOTH VISIBLE SIDE BY SIDE)
# ==============================================================================
col_leo, col_yc = st.columns(2)

with col_leo:
    badge = '<span class="badge-ok">ACTIVE</span>' if run_leo else '<span class="badge-off">OFF</span>'
    st.markdown(f'<div class="strat-card"><h4>⚡ Strategy 1: LEO Quanta {badge}</h4>', unsafe_allow_html=True)
    st.write(f"**State:** `{leo_res['status']}` | **Day Low:** `{leo_res['day_low']}`")
    c1, c2, c3 = st.columns(3)
    c1.metric("Entries", leo_res["entries"])
    c2.metric("Targets", leo_res["targets"])
    c3.metric("SL Hits", leo_res["sl_hits"])
    if leo_res["active_trade"]:
        at = leo_res["active_trade"]
        st.info(
            f"**Open Trade:** Entry `{at['entry']:.2f}` | SL `{at['sl']:.2f}` | "
            f"Target `{at['target']:.2f}` | Qty `{at['qty']}` ({at['lots']} lots)"
        )
    else:
        st.caption("No open LEO Quanta position. Unfilled setups hide with zero cooldown.")
    st.markdown("</div>", unsafe_allow_html=True)

with col_yc:
    if not run_yc:
        badge = '<span class="badge-off">OFF</span>'
    elif is_2m_ok:
        badge = '<span class="badge-ok">2M CANDLE ONLY</span>'
    else:
        badge = '<span class="badge-wait">WAITING 2M TF</span>'

    st.markdown(f'<div class="strat-card"><h4>🕯️ Strategy 2: Yellow Candle (2M) {badge}</h4>', unsafe_allow_html=True)
    st.write(f"**State:** `{yc_res['status']}` | **Rule:** `2-Minute Candle Only`")
    y1, y2, y3 = st.columns(3)
    y1.metric("Entries", yc_res["entries"])
    y2.metric("Targets Hit", yc_res["targets_hit"])
    y3.metric("SL Hits", yc_res["sl_hits"])

    if not is_2m_ok:
        st.warning("Yellow Candle strategy is strictly restricted to **2-minute (`2min`)** candles. Switch timeframe to `2min` or supply 2-minute OHLC bars to activate.")
    elif yc_res["yellow_candle_found"]:
        st.success(
            f"**Yellow Candle @ {yc_res['yellow_bar_time']}** → Entry `{yc_res['entry']:.2f}` | SL `{yc_res['sl']:.2f}`"
        )
        if yc_res["visible_targets"]:
            tgt_summary = " • ".join([f"{t['label']}: {t['price']} (+₹{t['profit']:,.0f})" for t in yc_res["visible_targets"]])
            st.caption(f"**Target(s):** {tgt_summary}")
    else:
        st.caption("Scanning 2-minute candles for first valid one-sided wick candle within max range %.")
    st.markdown("</div>", unsafe_allow_html=True)

# ==============================================================================
# 9. SIGNAL LOG & RECENT CANDLES
# ==============================================================================
st.subheader("📋 Combined Strategy Signal & Execution Log")
all_events = leo_res["events"] + yc_res["events"]
if all_events:
    ev_df = pd.DataFrame(all_events).sort_values("time", ascending=False)
    st.dataframe(ev_df, use_container_width=True, hide_index=True)
else:
    st.info("No trade signals triggered yet in the current session window.")

with st.expander("View Recent OHLC Candles"):
    st.dataframe(df.tail(20), use_container_width=True, hide_index=True)
