from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import random
from typing import Dict, List, Optional, Tuple
import streamlit as st

EPS = 1e-9
YELLOW_TIMEFRAME_MINUTES = 2


@dataclass(frozen=True)
class Rules:
    lot_size: int = 65
    risk_per_trade: float = 2500.0
    rr_ratio: float = 2.0  # Matches T1 | 2R on your chart
    price_min: float = 50.0
    price_max: float = 1500.0  # Widened so deep-ITM/high-premium strikes like 991.30 are included
    min_candle_pts: float = 2.0
    max_candle_pts: float = 40.0
    max_wick_tolerance_pts: float = 0.50
    require_green_candle: bool = True
    max_entries_per_side_per_day: int = 1  # 1 CE + 1 PE per day
    timeframe_minutes: int = YELLOW_TIMEFRAME_MINUTES
    mintick: float = 0.05


@dataclass
class Candle:
    time: datetime
    open: float
    high: float
    low: float
    close: float


@dataclass
class Trade:
    trade_date: date
    strike: str
    side: str
    mode: str
    entry_time: datetime
    entry: float
    stop: float
    target: float
    lots: int
    qty: int
    tags: str
    status: str = "OPEN"
    exit_time: Optional[datetime] = None
    pnl: float = 0.0


def group_candles(candles: List[Candle], tf_minutes: int = YELLOW_TIMEFRAME_MINUTES) -> List[Candle]:
    """Aggregates 1-minute or base candles into strict 2-minute Yellow Candle bars."""
    tf = max(1, int(tf_minutes))
    if not candles:
        return []
    if tf == 1:
        return list(candles)

    grouped: List[Candle] = []
    bucket_start: Optional[datetime] = None
    bucket: List[Candle] = []

    for c in sorted(candles, key=lambda x: x.time):
        mins_since_open = (c.time.hour * 60 + c.time.minute) - (9 * 60 + 15)
        slot_index = max(0, mins_since_open // tf)
        slot_time = c.time.replace(hour=9, minute=15, second=0, microsecond=0) + timedelta(minutes=slot_index * tf)

        if bucket_start is None:
            bucket_start = slot_time

        if slot_time != bucket_start and bucket:
            grouped.append(
                Candle(
                    time=bucket_start,
                    open=bucket[0].open,
                    high=max(x.high for x in bucket),
                    low=min(x.low for x in bucket),
                    close=bucket[-1].close,
                )
            )
            bucket = [c]
            bucket_start = slot_time
        else:
            bucket.append(c)

    if bucket and bucket_start is not None:
        grouped.append(
            Candle(
                time=bucket_start,
                open=bucket[0].open,
                high=max(x.high for x in bucket),
                low=min(x.low for x in bucket),
                close=bucket[-1].close,
            )
        )

    return grouped


def is_yellow_candle(c: Candle, rules: Rules) -> bool:
    """Checks for a single-sided wickless Yellow Candle setup on a 2-minute bar."""
    pts = c.high - c.low
    if pts <= 0.0:
        return False
    if not (rules.min_candle_pts - EPS <= pts <= rules.max_candle_pts + EPS):
        return False
    if rules.require_green_candle and not (c.close > c.open + EPS):
        return False

    body_top = max(c.open, c.close)
    body_bot = min(c.open, c.close)
    upper_wick = max(0.0, c.high - body_top)
    lower_wick = max(0.0, body_bot - c.low)
    wick_cap = max(rules.mintick, rules.max_wick_tolerance_pts)

    return (upper_wick <= wick_cap + EPS) or (lower_wick <= wick_cap + EPS)


def run_strike(
    candles: List[Candle],
    rules: Rules,
    strike: str = "",
    side: str = "CE",
) -> Optional[Trade]:
    """Evaluates Yellow Candle on 2m candles for a single strike and single date."""
    two_min_bars = group_candles(candles, YELLOW_TIMEFRAME_MINUTES)
    yellow_high: Optional[float] = None
    yellow_low: Optional[float] = None
    yellow_idx: Optional[int] = None

    for idx, bar in enumerate(two_min_bars):
        if yellow_high is None:
            if rules.price_min <= bar.close <= rules.price_max and is_yellow_candle(bar, rules):
                yellow_high = bar.high
                yellow_low = bar.low
                yellow_idx = idx
            continue

        if yellow_idx is not None and idx > yellow_idx and bar.high > yellow_high + EPS:
            entry = round(yellow_high + rules.mintick, 2)
            stop = round(yellow_low, 2) if yellow_low is not None else 0.0
            if not (rules.price_min <= entry <= rules.price_max) or entry <= stop + EPS:
                break

            risk_pts = entry - stop
            lots = max(1, int(round(rules.risk_per_trade / (risk_pts * rules.lot_size))))
            qty = lots * rules.lot_size
            target = round(entry + (risk_pts * rules.rr_ratio), 2)

            trade = Trade(
                trade_date=bar.time.date(),
                strike=strike,
                side=side,
                mode="YELLOW 2M (1/SIDE)",
                entry_time=bar.time,
                entry=entry,
                stop=stop,
                target=target,
                lots=lots,
                qty=qty,
                tags="YELLOW CANDLE",
            )

            for later in two_min_bars[idx + 1 :]:
                if later.high >= trade.target - EPS:
                    trade.status = "TARGET HIT"
                    trade.exit_time = later.time
                    trade.pnl = round((trade.target - trade.entry) * trade.qty, 2)
                    break
                if later.low <= trade.stop + EPS:
                    trade.status = "SL HIT"
                    trade.exit_time = later.time
                    trade.pnl = round((trade.stop - trade.entry) * trade.qty, 2)
                    break
            else:
                if two_min_bars:
                    trade.pnl = round((two_min_bars[-1].close - trade.entry) * trade.qty, 2)

            return trade

    return None


def scan_day_both_sides(
    strikes: Dict[str, Tuple[str, List[Candle]]],
    rules: Rules,
) -> Tuple[List[Trade], List[dict]]:
    """Returns up to 1 CE + 1 PE trade per day AND a full CE/PE strike scanner table."""
    ce_candidates: List[Trade] = []
    pe_candidates: List[Trade] = []
    scanner_rows: List[dict] = []

    for label, (side, candles) in strikes.items():
        bars_2m = group_candles(candles, YELLOW_TIMEFRAME_MINUTES)
        if not bars_2m:
            continue
        latest = bars_2m[-1].close
        in_range = rules.price_min <= latest <= rules.price_max
        trade = run_strike(candles, rules, strike=label, side=side)

        scanner_rows.append(
            {
                "Strike": label,
                "Side": side,
                "2m Bars": len(bars_2m),
                "LTP (₹)": round(latest, 2),
                "In Price Range": "YES" if in_range else "NO",
                "Yellow Signal": f"BUY @ {trade.entry}" if trade else "WAITING",
                "SL (₹)": trade.stop if trade else "-",
                "Target (₹)": trade.target if trade else "-",
                "Status": trade.status if trade else "-",
                "P&L (₹)": round(trade.pnl, 2) if trade else 0.0,
            }
        )

        if trade:
            if side == "CE":
                ce_candidates.append(trade)
            else:
                pe_candidates.append(trade)

    selected: List[Trade] = []
    cap = max(1, int(rules.max_entries_per_side_per_day))
    if ce_candidates:
        ce_candidates.sort(key=lambda t: (t.entry_time, (t.entry - t.stop)))
        selected.extend(ce_candidates[:cap])
    if pe_candidates:
        pe_candidates.sort(key=lambda t: (t.entry_time, (t.entry - t.stop)))
        selected.extend(pe_candidates[:cap])

    selected.sort(key=lambda t: (t.side, t.entry_time))
    return selected, scanner_rows


def generate_multi_day_sample(
    num_days: int,
    atm_strike: int,
    strike_step: int,
    num_strikes_each_side: int,
    seed: int = 42,
) -> Dict[date, Dict[str, Tuple[str, List[Candle]]]]:
    """Generates sample 1m CE & PE option candles across multiple dates."""
    end_dt = date(2026, 12, 24)  # Matches Thu 24 Dec '26 in your screenshot
    dates: List[date] = []
    cur = end_dt
    while len(dates) < num_days:
        if cur.weekday() < 5:
            dates.append(cur)
        cur -= timedelta(days=1)
    dates.reverse()

    strike_levels = [
        atm_strike + (i * strike_step)
        for i in range(-num_strikes_each_side, num_strikes_each_side + 1)
    ]

    all_days: Dict[date, Dict[str, Tuple[str, List[Candle]]]] = {}
    for d_idx, d in enumerate(dates):
        rng = random.Random(seed + d_idx * 101)
        day_start = datetime.combine(d, time(9, 15))
        day_map: Dict[str, Tuple[str, List[Candle]]] = {}

        for s in strike_levels:
            for side in ("CE", "PE"):
                label = f"NIFTY 29 DEC {s} {side}"
                # Realistic premium curve based on moneyness
                if side == "CE":
                    base_px = max(65.0, 480.0 + (atm_strike - s) * 0.72)
                else:
                    base_px = max(65.0, 480.0 + (s - atm_strike) * 0.72)

                # On Thu 24 Dec 2026, mirror the ~991.30 CE chart level for 24500 CE
                if d == date(2026, 12, 24) and s == 24500 and side == "CE":
                    base_px = 972.0

                px = base_px
                bars: List[Candle] = []
                for m in range(180):
                    ts = day_start + timedelta(minutes=m)
                    drift = rng.uniform(-2.0, 2.3)
                    o = round(max(15.0, px), 2)
                    c = round(max(15.0, o + drift), 2)

                    if m in (6, 7) and d == date(2026, 12, 24) and s == 24500 and side == "CE":
                        o, l, h, c = 964.55, 964.55, 991.25, 990.50
                    elif m in (16, 17, 42, 43) and rng.random() < 0.75:
                        c = round(o + rng.uniform(3.5, 9.0), 2)
                        h = round(c, 2)
                        l = round(o, 2)
                    else:
                        h = round(max(o, c) + rng.uniform(0.4, 3.8), 2)
                        l = round(min(o, c) - rng.uniform(0.4, 3.8), 2)

                    bars.append(Candle(time=ts, open=o, high=h, low=l, close=c))
                    px = c

                day_map[label] = (side, bars)

        all_days[d] = day_map

    return all_days


def main() -> None:
    st.set_page_config(
        page_title="LEO QUANTA — Yellow Candle (2M | CE + PE | Date-Wise)",
        page_icon="🦁",
        layout="wide",
    )

    st.title("LEO QUANTA — Yellow Candle Scanner (2-Min | CE + PE | Date-Wise)")
    st.caption("Single-sided wickless 2-minute breakout • Both CE & PE shown • Date-wise scanner")

    with st.sidebar:
        st.header("1. Strike & Range Selection")
        atm_strike = int(st.number_input("ATM Strike", min_value=10000, max_value=100000, value=24500, step=50))
        strike_step = int(st.selectbox("Strike Step", [50, 100], index=0))
        strikes_each_side = int(st.slider("Strikes Each Side of ATM", min_value=1, max_value=6, value=3))

        price_min = float(st.number_input("Min Option Price (₹)", min_value=1.0, max_value=5000.0, value=50.0, step=25.0))
        price_max = float(st.number_input("Max Option Price (₹)", min_value=50.0, max_value=10000.0, value=1500.0, step=50.0))

        st.header("2. Strategy Parameters")
        st.selectbox("Candle Timeframe", options=["2 Min (Locked)"], index=0, disabled=True)
        max_per_side = int(st.number_input("Max Entries Per Side/Day (CE & PE)", min_value=1, max_value=3, value=1))
        lot_size = int(st.number_input("Lot Size", min_value=1, max_value=5000, value=65, step=5))
        risk_per_trade = float(st.number_input("Risk Per Trade (₹)", min_value=500.0, max_value=500000.0, value=2500.0, step=250.0))
        rr_ratio = float(st.number_input("Risk : Reward (T1)", min_value=1.0, max_value=10.0, value=2.0, step=0.5))
        min_candle_pts = float(st.number_input("Min 2m Candle Points", min_value=0.1, max_value=100.0, value=2.0, step=0.5))
        max_candle_pts = float(st.number_input("Max 2m Candle Points", min_value=1.0, max_value=500.0, value=40.0, step=1.0))
        max_wick_tol = float(st.number_input("Wick Tolerance (pts)", min_value=0.0, max_value=10.0, value=0.50, step=0.05))
        require_green = st.checkbox("Require Bullish (Close > Open)", value=True)

        st.header("3. Date-Wise Scanner")
        num_days = int(st.slider("Trading Days to Scan", min_value=1, max_value=10, value=5))
        seed = int(st.number_input("Sample Data Seed", min_value=1, max_value=9999, value=42, step=1))

    rules = Rules(
        lot_size=lot_size,
        risk_per_trade=risk_per_trade,
        rr_ratio=rr_ratio,
        price_min=price_min,
        price_max=price_max,
        min_candle_pts=min_candle_pts,
        max_candle_pts=max_candle_pts,
        max_wick_tolerance_pts=max_wick_tol,
        require_green_candle=require_green,
        max_entries_per_side_per_day=max_per_side,
        timeframe_minutes=YELLOW_TIMEFRAME_MINUTES,
        mintick=0.05,
    )

    multi_day_data = generate_multi_day_sample(
        num_days=num_days,
        atm_strike=atm_strike,
        strike_step=strike_step,
        num_strikes_each_side=strikes_each_side,
        seed=seed,
    )

    available_dates = sorted(multi_day_data.keys(), reverse=True)
    selected_date = st.selectbox(
        "Select Date to Inspect (CE + PE Scanner & Trades)",
        options=available_dates,
        index=0,
        format_func=lambda d: d.strftime("%a, %d %b %Y"),
    )

    # Run date-wise summary across all days
    date_wise_summary: List[dict] = []
    selected_day_trades: List[Trade] = []
    selected_day_scanner: List[dict] = []

    for d in available_dates:
        trades_d, scanner_d = scan_day_both_sides(multi_day_data[d], rules)
        ce_t = next((t for t in trades_d if t.side == "CE"), None)
        pe_t = next((t for t in trades_d if t.side == "PE"), None)
        day_pnl = round(sum(t.pnl for t in trades_d), 2)

        date_wise_summary.append(
            {
                "Date": d.strftime("%Y-%m-%d (%a)"),
                "CE Signal": f"{ce_t.strike} @ {ce_t.entry}" if ce_t else "NONE",
                "CE P&L (₹)": round(ce_t.pnl, 2) if ce_t else 0.0,
                "PE Signal": f"{pe_t.strike} @ {pe_t.entry}" if pe_t else "NONE",
                "PE P&L (₹)": round(pe_t.pnl, 2) if pe_t else 0.0,
                "Total P&L (₹)": day_pnl,
            }
        )

        if d == selected_date:
            selected_day_trades = trades_d
            selected_day_scanner = scanner_d

    # KPI Row for selected date
    ce_count = sum(1 for t in selected_day_trades if t.side == "CE")
    pe_count = sum(1 for t in selected_day_trades if t.side == "PE")
    day_total_pnl = sum(t.pnl for t in selected_day_trades)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Selected Date", selected_date.strftime("%d %b %Y"))
    c2.metric("CE Entries", f"{ce_count} / {max_per_side}")
    c3.metric("PE Entries", f"{pe_count} / {max_per_side}")
    c4.metric("Day P&L (CE + PE)", f"₹{day_total_pnl:,.2f}")

    # Both CE and PE Trades Side-by-Side
    st.subheader(f"CE & PE Trades — {selected_date.strftime('%a, %d %b %Y')}")
    ce_col, pe_col = st.columns(2)
    with ce_col:
        st.markdown("#### 🟢 CALL (CE)")
        ce_rows = [
            {
                "Strike": t.strike,
                "Entry Time": t.entry_time.strftime("%H:%M"),
                "Entry": t.entry,
                "SL": t.stop,
                "Target": t.target,
                "Status": t.status,
                "P&L (₹)": t.pnl,
            }
            for t in selected_day_trades
            if t.side == "CE"
        ]
        if ce_rows:
            st.dataframe(ce_rows, use_container_width=True)
        else:
            st.info("No CE Yellow Candle breakout on this date.")

    with pe_col:
        st.markdown("#### 🔴 PUT (PE)")
        pe_rows = [
            {
                "Strike": t.strike,
                "Entry Time": t.entry_time.strftime("%H:%M"),
                "Entry": t.entry,
                "SL": t.stop,
                "Target": t.target,
                "Status": t.status,
                "P&L (₹)": t.pnl,
            }
            for t in selected_day_trades
            if t.side == "PE"
        ]
        if pe_rows:
            st.dataframe(pe_rows, use_container_width=True)
        else:
            st.info("No PE Yellow Candle breakout on this date.")

    # Full CE & PE Strike Scanner Table
    st.subheader(f"Live CE + PE Strike Scanner — {selected_date.strftime('%a, %d %b %Y')}")
    ce_scan = [r for r in selected_day_scanner if r["Side"] == "CE"]
    pe_scan = [r for r in selected_day_scanner if r["Side"] == "PE"]
    sc1, sc2 = st.columns(2)
    with sc1:
        st.markdown("**CE Strikes**")
        st.dataframe(ce_scan, use_container_width=True)
    with sc2:
        st.markdown("**PE Strikes**")
        st.dataframe(pe_scan, use_container_width=True)

    # Date-Wise Summary Scanner
    st.subheader("Date-Wise Scanner Summary (All Scanned Days)")
    st.dataframe(date_wise_summary, use_container_width=True)


if __name__ == "__main__":
    main()
