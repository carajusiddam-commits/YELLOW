from dataclasses import dataclass
from datetime import datetime, time, timedelta
import math
import random
from typing import Dict, List, Optional, Tuple
import streamlit as st

EPS = 1e-9
YELLOW_TIMEFRAME_MINUTES = 2


@dataclass(frozen=True)
class Rules:
    lot_size: int = 65
    risk_per_trade: float = 2500.0
    target_amount: float = 10000.0
    price_min: float = 50.0
    price_max: float = 350.0
    min_candle_pts: float = 2.0
    max_candle_pts: float = 25.0
    max_wick_tolerance_pts: float = 0.25
    require_green_candle: bool = True
    max_trades_per_day: int = 1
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
        mins_since_midnight = (c.time.hour * 60 + c.time.minute) - (9 * 60 + 15)
        slot_index = max(0, mins_since_midnight // tf)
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

    single_sided_wickless = (upper_wick <= wick_cap + EPS) or (lower_wick <= wick_cap + EPS)
    return single_sided_wickless


def run_strike(
    candles: List[Candle],
    rules: Rules,
    strike: str = "",
    side: str = "CE",
) -> List[Trade]:
    """Evaluates Yellow Candle on 2m candles with a strict limit of 1 entry per day."""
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
            target = round(entry + (rules.target_amount / qty), 2)

            trade = Trade(
                strike=strike,
                side=side,
                mode="YELLOW 2M (1/DAY)",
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

            # Enforce strict 1 entry per day for this strike
            return [trade]

    return []


def scan_day(strikes: Dict[str, Tuple[str, List[Candle]]], rules: Rules) -> List[Trade]:
    """Returns at most 1 Yellow Candle trade across all scanned strikes for the day."""
    candidates: List[Trade] = []
    for label, (side, candles) in strikes.items():
        candidates.extend(run_strike(candles, rules, strike=label, side=side))

    ordered = sorted(candidates, key=lambda t: (t.entry_time, (t.entry - t.stop)))
    return ordered[: max(1, int(rules.max_trades_per_day))]


def generate_sample_session(seed: int = 42) -> Dict[str, Tuple[str, List[Candle]]]:
    """Generates sample 1m option candles for NIFTY CE/PE strikes for preview/testing."""
    rng = random.Random(seed)
    session_date = datetime.combine(datetime.today().date(), time(9, 15))
    strikes_spec = [
        ("NIFTY 24500 CE", "CE", 142.0),
        ("NIFTY 24550 CE", "CE", 118.0),
        ("NIFTY 24500 PE", "PE", 136.0),
        ("NIFTY 24450 PE", "PE", 112.0),
    ]
    data: Dict[str, Tuple[str, List[Candle]]] = {}

    for label, side, start_px in strikes_spec:
        px = start_px
        bars: List[Candle] = []
        for m in range(180):  # 09:15 to 12:15
            ts = session_date + timedelta(minutes=m)
            drift = rng.uniform(-1.8, 2.2) if side == "CE" else rng.uniform(-2.0, 2.0)
            o = round(max(10.0, px), 2)
            c = round(max(10.0, o + drift), 2)
            # Occasionally produce a clean single-sided wickless 2m pair
            if m in (16, 17, 42, 43) and rng.random() < 0.7:
                c = round(o + rng.uniform(3.0, 7.5), 2)
                h = round(c, 2)
                l = round(o, 2)
            else:
                h = round(max(o, c) + rng.uniform(0.4, 3.5), 2)
                l = round(min(o, c) - rng.uniform(0.4, 3.5), 2)
            bars.append(Candle(time=ts, open=o, high=h, low=l, close=c))
            px = c
        data[label] = (side, bars)

    return data


def main() -> None:
    st.set_page_config(
        page_title="LEO QUANTA — Yellow Candle (2M, 1 Entry/Day)",
        page_icon="🦁",
        layout="wide",
    )

    st.title("LEO QUANTA — Yellow Candle Scanner (2-Min | 1 Entry/Day)")
    st.caption("Single-sided wickless 2-minute candle breakout • Strict 1 entry per day")

    with st.sidebar:
        st.header("Strategy Parameters")
        st.selectbox("Candle Timeframe", options=["2 Min (Locked)"], index=0, disabled=True)
        st.number_input("Max Entries Per Day", min_value=1, max_value=1, value=1, disabled=True)

        lot_size = int(st.number_input("Lot Size", min_value=1, max_value=5000, value=65, step=5))
        risk_per_trade = float(st.number_input("Risk Per Trade (₹)", min_value=500.0, max_value=500000.0, value=2500.0, step=250.0))
        target_amount = float(st.number_input("Target Amount (₹)", min_value=500.0, max_value=1000000.0, value=10000.0, step=500.0))
        price_min = float(st.number_input("Min Option Price (₹)", min_value=1.0, max_value=5000.0, value=50.0, step=5.0))
        price_max = float(st.number_input("Max Option Price (₹)", min_value=10.0, max_value=10000.0, value=350.0, step=10.0))
        min_candle_pts = float(st.number_input("Min 2m Candle Points", min_value=0.1, max_value=100.0, value=2.0, step=0.5))
        max_candle_pts = float(st.number_input("Max 2m Candle Points", min_value=1.0, max_value=500.0, value=25.0, step=1.0))
        max_wick_tol = float(st.number_input("Wick Tolerance (pts)", min_value=0.0, max_value=10.0, value=0.25, step=0.05))
        require_green = st.checkbox("Require Bullish (Close > Open)", value=True)
        seed = int(st.number_input("Sample Data Seed", min_value=1, max_value=9999, value=42, step=1))

    rules = Rules(
        lot_size=lot_size,
        risk_per_trade=risk_per_trade,
        target_amount=target_amount,
        price_min=price_min,
        price_max=price_max,
        min_candle_pts=min_candle_pts,
        max_candle_pts=max_candle_pts,
        max_wick_tolerance_pts=max_wick_tol,
        require_green_candle=require_green,
        max_trades_per_day=1,
        timeframe_minutes=YELLOW_TIMEFRAME_MINUTES,
        mintick=0.05,
    )

    session_data = generate_sample_session(seed=seed)
    trades = scan_day(session_data, rules)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Timeframe", "2 Minutes")
    col2.metric("Daily Entry Cap", "1 Trade / Day")
    col3.metric("Signals Triggered Today", str(len(trades)))
    total_pnl = sum(t.pnl for t in trades)
    col4.metric("Session P&L (₹)", f"₹{total_pnl:,.2f}")

    st.subheader("Daily Yellow Candle Execution (Max 1 Entry)")
    if not trades:
        st.info("No qualifying 2-minute Yellow Candle breakout occurred under the current filters.")
    else:
        rows = [
            {
                "Strike": t.strike,
                "Side": t.side,
                "Mode": t.mode,
                "Entry Time": t.entry_time.strftime("%H:%M"),
                "Entry": t.entry,
                "SL": t.stop,
                "Target": t.target,
                "Lots": t.lots,
                "Qty": t.qty,
                "Status": t.status,
                "Exit Time": t.exit_time.strftime("%H:%M") if t.exit_time else "-",
                "P&L (₹)": t.pnl,
            }
            for t in trades
        ]
        st.dataframe(rows, use_container_width=True)

    st.subheader("2-Minute Candle Count Per Scanned Strike")
    summary_rows = [
        {
            "Strike": label,
            "Side": side,
            "2m Bars Built": len(group_candles(bars, YELLOW_TIMEFRAME_MINUTES)),
            "Latest 2m Close": group_candles(bars, YELLOW_TIMEFRAME_MINUTES)[-1].close,
        }
        for label, (side, bars) in session_data.items()
    ]
    st.dataframe(summary_rows, use_container_width=True)


if __name__ == "__main__":
    main()
