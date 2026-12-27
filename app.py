from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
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
    price_min: float = 120.0
    price_max: float = 150.0
    max_yellow_range_pct: float = 10.0
    max_sl_pct: float = 15.0
    require_green_trigger: bool = True
    max_ce_per_day: int = 1
    max_pe_per_day: int = 1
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
class YellowSetup:
    candle_time: datetime
    high: float
    low: float
    range_pts: float
    range_pct: float
    wick_side: str


@dataclass
class TargetLevel:
    label: str       # T1 .. T9
    r_multiple: int  # 2R .. 10R
    price: float
    profit: float
    reached: bool


@dataclass
class Trade:
    trade_date: date
    strike: str
    side: str
    mode: str
    yellow_time: datetime
    entry_time: datetime
    entry: float
    stop: float
    risk_pts: float
    lots: int
    qty: int
    actual_risk: float
    purchase_value: float
    targets: List[TargetLevel]
    highest_reached_label: str
    status: str = "OPEN AT EOD"
    exit_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    pnl: float = 0.0


def to_ticks(val: float, mintick: float) -> int:
    return int(round(val / mintick))


def group_2m_candles(candles: List[Candle], tf_minutes: int = YELLOW_TIMEFRAME_MINUTES) -> List[Candle]:
    """Aggregates candles into strict 2-minute session bars starting at 09:15."""
    tf = max(1, int(tf_minutes))
    if not candles:
        return []

    grouped: List[Candle] = []
    bucket_start: Optional[datetime] = None
    bucket: List[Candle] = []

    for c in sorted(candles, key=lambda x: x.time):
        mins_since_open = (c.time.hour * 60 + c.time.minute) - (9 * 60 + 15)
        slot_idx = max(0, mins_since_open // tf)
        slot_dt = c.time.replace(hour=9, minute=15, second=0, microsecond=0) + timedelta(minutes=slot_idx * tf)

        if bucket_start is None:
            bucket_start = slot_dt

        if slot_dt != bucket_start and bucket:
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
            bucket_start = slot_dt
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


def evaluate_yellow_candle(c: Candle, rules: Rules) -> Optional[YellowSetup]:
    """Pine Script Yellow Candle check:
    - Single-sided wick (not both upper & lower wick present)
    - ((high - low) / high) * 100 <= max_yellow_range_pct
    """
    mt = rules.mintick
    o_t = to_ticks(c.open, mt)
    h_t = to_ticks(c.high, mt)
    l_t = to_ticks(c.low, mt)
    c_t = to_ticks(c.close, mt)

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
        wick_side = "LOWER WICK ONLY"
    elif has_upper_wick and not has_lower_wick:
        wick_side = "UPPER WICK ONLY"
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


def find_first_yellow_candle(
    bars_2m: List[Candle],
    rules: Rules,
    ignore_price_range: bool = False,
) -> Optional[Tuple[int, YellowSetup]]:
    """Finds the first qualifying Yellow Candle on 2m bars."""
    for idx, bar in enumerate(bars_2m):
        if not ignore_price_range:
            in_range = (rules.price_min - EPS <= bar.close <= rules.price_max + EPS) or (
                rules.price_min - EPS <= bar.high <= rules.price_max + EPS
            )
            if not in_range:
                continue
        setup = evaluate_yellow_candle(bar, rules)
        if setup is not None:
            return idx, setup
    return None


def build_t1_to_t9_targets(entry: float, risk_pts: float, qty: int, bars_after: List[Candle]) -> List[TargetLevel]:
    """Builds Pine Script T1/2R through T9/10R target ladder and checks which targets were hit."""
    levels: List[TargetLevel] = []
    max_high_after = max((b.high for b in bars_after), default=entry)
    for r in range(2, 11):  # 2R..10R => T1..T9
        t_idx = r - 1
        t_price = round(entry + r * risk_pts, 2)
        t_profit = round(qty * (t_price - entry), 2)
        reached = max_high_after >= t_price - EPS
        levels.append(
            TargetLevel(
                label=f"T{t_idx}",
                r_multiple=r,
                price=t_price,
                profit=t_profit,
                reached=reached,
            )
        )
    return levels


def run_strike_yellow_2m(
    candles: List[Candle],
    rules: Rules,
    strike: str,
    side: str,
    ignore_price_range: bool = False,
) -> Tuple[Optional[YellowSetup], Optional[Trade]]:
    """Evaluates Yellow Candle on 2m candles (max 1 entry per strike/day).
    Entry candle is above entry (high > entry) and below is exit (low < stop).
    """
    bars_2m = group_2m_candles(candles, YELLOW_TIMEFRAME_MINUTES)
    found = find_first_yellow_candle(bars_2m, rules, ignore_price_range=ignore_price_range)
    if not found:
        return None, None

    yc_idx, yc = found
    entry_price = round(yc.high, 2)
    sl_price = round(yc.low, 2)
    risk_pts = round(entry_price - sl_price, 2)

    if risk_pts <= EPS:
        return yc, None

    sl_pct = (risk_pts / entry_price) * 100.0
    if sl_pct > rules.max_sl_pct + EPS:
        return yc, None

    if not ignore_price_range and not (rules.price_min - EPS <= entry_price <= rules.price_max + EPS):
        return yc, None

    lots = max(1, int(math.floor((rules.risk_per_trade / risk_pts) / rules.lot_size + 0.5)))
    qty = lots * rules.lot_size
    actual_risk = round(risk_pts * qty, 2)
    purchase_value = round(entry_price * qty, 2)

    for idx in range(yc_idx + 1, len(bars_2m)):
        bar = bars_2m[idx]
        green_ok = (not rules.require_green_trigger) or (bar.close > bar.open + EPS)

        if bar.high > entry_price + EPS and green_ok:
            subsequent = bars_2m[idx + 1 :]
            targets = build_t1_to_t9_targets(entry_price, risk_pts, qty, subsequent)
            reached_targets = [t for t in targets if t.reached]
            highest_t = reached_targets[-1] if reached_targets else None

            trade = Trade(
                trade_date=bar.time.date(),
                strike=strike,
                side=side,
                mode="YELLOW 2M (1/SIDE)",
                yellow_time=yc.candle_time,
                entry_time=bar.time,
                entry=entry_price,
                stop=sl_price,
                risk_pts=risk_pts,
                lots=lots,
                qty=qty,
                actual_risk=actual_risk,
                purchase_value=purchase_value,
                targets=targets,
                highest_reached_label=f"{highest_t.label} ({highest_t.r_multiple}R)" if highest_t else "NONE",
            )

            # Below SL is exit (SL hit); otherwise highest reached target or EOD close
            sl_hit_bar: Optional[Candle] = None
            for later in subsequent:
                if later.low < sl_price - EPS:
                    sl_hit_bar = later
                    break

            if sl_hit_bar is not None and not highest_t:
                trade.status = "SL HIT"
                trade.exit_time = sl_hit_bar.time
                trade.exit_price = sl_price
                trade.pnl = round((sl_price - entry_price) * qty, 2)
            elif highest_t is not None:
                trade.status = f"HIT {highest_t.label} ({highest_t.r_multiple}R)"
                trade.exit_time = bars_2m[-1].time
                trade.exit_price = highest_t.price
                trade.pnl = highest_t.profit
            else:
                trade.status = "OPEN AT EOD"
                trade.exit_time = bars_2m[-1].time
                trade.exit_price = round(bars_2m[-1].close, 2)
                trade.pnl = round((bars_2m[-1].close - entry_price) * qty, 2)

            return yc, trade

    return yc, None


def scan_day_ce_pe(
    strikes: Dict[str, Tuple[str, List[Candle]]],
    rules: Rules,
) -> Tuple[List[Trade], List[dict]]:
    """Enforces DAILY TWO ENTRY ONLY: max 1 CE entry and max 1 PE entry per day."""
    ce_trades: List[Trade] = []
    pe_trades: List[Trade] = []
    scanner_rows: List[dict] = []

    for label, (side, candles) in strikes.items():
        bars_2m = group_2m_candles(candles, YELLOW_TIMEFRAME_MINUTES)
        yc, trade = run_strike_yellow_2m(candles, rules, strike=label, side=side)
        ltp = round(bars_2m[-1].close, 2) if bars_2m else 0.0
        in_range = rules.price_min - EPS <= ltp <= rules.price_max + EPS

        t1_val = trade.targets[0].price if trade else "-"
        t3_val = trade.targets[2].price if trade else "-"
        t9_val = trade.targets[-1].price if trade else "-"

        scanner_rows.append(
            {
                "Strike": label,
                "Side": side,
                "2m Bars": len(bars_2m),
                "LTP (₹)": ltp,
                "In Range": "YES" if in_range else "NO",
                "Yellow 2m": yc.candle_time.strftime("%H:%M") if yc else "-",
                "Entry": trade.entry if trade else (round(yc.high, 2) if yc else "-"),
                "SL (Below=Exit)": trade.stop if trade else (round(yc.low, 2) if yc else "-"),
                "T1 (2R)": t1_val,
                "T3 (4R)": t3_val,
                "T9 (10R)": t9_val,
                "Status": trade.status if trade else ("YELLOW FOUND" if yc else "NO SETUP"),
                "P&L (₹)": trade.pnl if trade else 0.0,
            }
        )

        if trade:
            if side == "CE":
                ce_trades.append(trade)
            elif side == "PE":
                pe_trades.append(trade)

    ce_trades.sort(key=lambda t: (t.entry_time, t.entry))
    pe_trades.sort(key=lambda t: (t.entry_time, t.entry))

    selected: List[Trade] = []
    selected.extend(ce_trades[: max(0, int(rules.max_ce_per_day))])
    selected.extend(pe_trades[: max(0, int(rules.max_pe_per_day))])
    selected.sort(key=lambda t: (t.side, t.entry_time))

    return selected, scanner_rows


def generate_multi_day_sample(
    num_days: int,
    price_min: float,
    price_max: float,
    seed: int = 2026,
) -> Dict[date, Dict[str, Tuple[str, List[Candle]]]]:
    """Generates multi-day 1m CE & PE option candles in the selected strike range."""
    end_dt = date(2026, 12, 24)
    dates: List[date] = []
    cur = end_dt
    while len(dates) < num_days:
        if cur.weekday() < 5:
            dates.append(cur)
        cur -= timedelta(days=1)
    dates.reverse()

    mid_px = round((price_min + price_max) / 2.0, 2)
    low_band = round(price_min + (price_max - price_min) * 0.25, 2)
    high_band = round(price_min + (price_max - price_min) * 0.75, 2)

    strike_specs = [
        ("NIFTY 29 DEC 24600 CE", "CE", mid_px),
        ("NIFTY 29 DEC 24650 CE", "CE", low_band),
        ("NIFTY 29 DEC 24400 PE", "PE", high_band),
        ("NIFTY 29 DEC 24350 PE", "PE", low_band),
    ]

    all_days: Dict[date, Dict[str, Tuple[str, List[Candle]]]] = {}
    for d_idx, d in enumerate(dates):
        rng = random.Random(seed + d_idx * 97)
        day_start = datetime.combine(d, time(9, 15))
        day_map: Dict[str, Tuple[str, List[Candle]]] = {}

        for s_idx, (label, side, base_px) in enumerate(strike_specs):
            px = round(min(price_max - 1.0, max(price_min + 1.0, base_px)), 2)
            bars: List[Candle] = []

            yc_start_m = 6 + (s_idx % 2) * 4
            yc_low = round(max(price_min + 0.5, px - 2.0), 2)
            yc_high = round(min(price_max - 0.5, yc_low + 3.8), 2)

            for m in range(180):
                ts = day_start + timedelta(minutes=m)
                if m == yc_start_m:
                    o, l, h, c = yc_low, yc_low, yc_high, yc_high
                elif m == yc_start_m + 1:
                    o, l, h, c = yc_high, yc_high, yc_high, yc_high
                elif m == yc_start_m + 2:
                    o = yc_high
                    l = round(yc_high - 0.2, 2)
                    h = round(min(price_max, yc_high + 7.5), 2)
                    c = round(min(price_max, yc_high + 6.8), 2)
                    px = c
                else:
                    drift = rng.uniform(-1.2, 1.4)
                    o = round(min(price_max - 0.2, max(price_min + 0.2, px)), 2)
                    c = round(min(price_max - 0.2, max(price_min + 0.2, o + drift)), 2)
                    h = round(min(price_max, max(o, c) + rng.uniform(0.3, 1.5)), 2)
                    l = round(max(price_min, min(o, c) - rng.uniform(0.3, 1.5)), 2)
                    px = c

                bars.append(Candle(time=ts, open=o, high=h, low=l, close=c))

            day_map[label] = (side, bars)

        all_days[d] = day_map

    return all_days


def main() -> None:
    st.set_page_config(
        page_title="BUSINESSMAN — Yellow Candle 2M (T1–T9 Targets | 1 CE + 1 PE)",
        page_icon="🦁",
        layout="wide",
    )

    st.title("BUSINESSMAN — Yellow Candle Scanner (2-Min | ₹120–₹150 | Max 1 CE + 1 PE/Day)")
    st.caption("Entry candle above entry • Below is exit • Full T1–T9 (2R–10R) targets • Previous Day Yellow Candle + Date-Wise Scanner")

    with st.sidebar:
        st.header("1. Instrument & Strike Range")
        inst_choice = st.selectbox("Instrument (Lot Size)", ["Auto (NIFTY = 65)", "NIFTY (65)", "SENSEX (20)"], index=0)
        lot_size = 20 if "SENSEX" in inst_choice else 65

        price_min = float(st.number_input("Strike / Price Min (₹)", min_value=1.0, max_value=5000.0, value=120.0, step=5.0))
        price_max = float(st.number_input("Strike / Price Max (₹)", min_value=10.0, max_value=5000.0, value=150.0, step=5.0))

        st.header("2. Daily Entry Cap & 2-Min Rules")
        st.selectbox("Candle Timeframe", ["2 Min (Locked)"], index=0, disabled=True)
        st.text_input("Daily Entry Limit", value="Max 2 Entries/Day (1 CE + 1 PE)", disabled=True)

        risk_per_trade = float(st.number_input("Risk Budget (₹)", min_value=100.0, max_value=500000.0, value=2500.0, step=100.0))
        max_yc_range_pct = float(st.number_input("Max Yellow Candle Size %", min_value=0.5, max_value=50.0, value=10.0, step=0.5))
        max_sl_pct = float(st.number_input("Max SL %", min_value=0.5, max_value=50.0, value=15.0, step=0.5))
        req_green = st.checkbox("Require Green Trigger Candle", value=True)

        st.header("3. Date-Wise & History")
        num_days = int(st.slider("Trading Days to Scan", min_value=2, max_value=10, value=5))
        seed = int(st.number_input("Sample Data Seed", min_value=1, max_value=9999, value=2026, step=1))

    rules = Rules(
        lot_size=lot_size,
        risk_per_trade=risk_per_trade,
        price_min=price_min,
        price_max=price_max,
        max_yellow_range_pct=max_yc_range_pct,
        max_sl_pct=max_sl_pct,
        require_green_trigger=req_green,
        max_ce_per_day=1,
        max_pe_per_day=1,
        timeframe_minutes=YELLOW_TIMEFRAME_MINUTES,
        mintick=0.05,
    )

    multi_day_map = generate_multi_day_sample(
        num_days=num_days,
        price_min=price_min,
        price_max=price_max,
        seed=seed,
    )
    sorted_dates_asc = sorted(multi_day_map.keys())
    sorted_dates_desc = list(reversed(sorted_dates_asc))

    selected_date = st.selectbox(
        "Select Date to Inspect",
        options=sorted_dates_desc,
        index=0,
        format_func=lambda d: d.strftime("%a, %d %b %Y"),
    )

    sel_idx_asc = sorted_dates_asc.index(selected_date)
    prev_date: Optional[date] = sorted_dates_asc[sel_idx_asc - 1] if sel_idx_asc > 0 else None

    # --- Previous Day's Yellow Candle ---
    st.subheader("Previous Day's Yellow Candle (2-Min)")
    if prev_date is None:
        st.info("No previous trading day in the selected range before this date.")
    else:
        prev_rows = []
        for label, (side, candles) in multi_day_map[prev_date].items():
            bars_2m = group_2m_candles(candles, YELLOW_TIMEFRAME_MINUTES)
            found = find_first_yellow_candle(bars_2m, rules)
            if found:
                _, yc = found
                prev_rows.append(
                    {
                        "Prev Date": prev_date.strftime("%Y-%m-%d"),
                        "Strike": label,
                        "Side": side,
                        "Yellow 2m": yc.candle_time.strftime("%H:%M"),
                        "Wick": yc.wick_side,
                        "Entry (High)": yc.high,
                        "SL (Low)": yc.low,
                        "Range (pts)": yc.range_pts,
                        "Range (%)": f"{yc.range_pct:.2f}%",
                    }
                )
        if prev_rows:
            st.dataframe(prev_rows, use_container_width=True)
        else:
            st.info(f"No Yellow Candle found on {prev_date.strftime('%Y-%m-%d')} in ₹{price_min:.0f}–₹{price_max:.0f}.")

    # --- Date-Wise Scanner ---
    date_wise_rows = []
    selected_trades: List[Trade] = []
    selected_scanner: List[dict] = []

    for d in sorted_dates_desc:
        trades_d, scanner_d = scan_day_ce_pe(multi_day_map[d], rules)
        ce_t = next((t for t in trades_d if t.side == "CE"), None)
        pe_t = next((t for t in trades_d if t.side == "PE"), None)
        day_pnl = round(sum(t.pnl for t in trades_d), 2)

        date_wise_rows.append(
            {
                "Date": d.strftime("%Y-%m-%d (%a)"),
                "CE Entry": f"{ce_t.strike} @ {ce_t.entry} (SL {ce_t.stop})" if ce_t else "NO CE ENTRY",
                "CE Highest Tgt": ce_t.highest_reached_label if ce_t else "-",
                "CE P&L (₹)": ce_t.pnl if ce_t else 0.0,
                "PE Entry": f"{pe_t.strike} @ {pe_t.entry} (SL {pe_t.stop})" if pe_t else "NO PE ENTRY",
                "PE Highest Tgt": pe_t.highest_reached_label if pe_t else "-",
                "PE P&L (₹)": pe_t.pnl if pe_t else 0.0,
                "Entries (Max 2)": len(trades_d),
                "Day P&L (₹)": day_pnl,
            }
        )

        if d == selected_date:
            selected_trades = trades_d
            selected_scanner = scanner_d

    ce_taken = sum(1 for t in selected_trades if t.side == "CE")
    pe_taken = sum(1 for t in selected_trades if t.side == "PE")
    sel_pnl = round(sum(t.pnl for t in selected_trades), 2)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Strike Range", f"₹{price_min:.0f} – ₹{price_max:.0f}")
    m2.metric("CE Entries Today", f"{ce_taken} / 1")
    m3.metric("PE Entries Today", f"{pe_taken} / 1")
    m4.metric("Selected Day P&L", f"₹{sel_pnl:,.2f}")

    # --- Selected Day CE & PE Trades + T1–T9 Targets ---
    st.subheader(f"Selected Day Trades (Max 1 CE + 1 PE) & T1–T9 Targets — {selected_date.strftime('%Y-%m-%d')}")
    if not selected_trades:
        st.info("No Yellow Candle breakout trades triggered on this date.")
    else:
        for tr in selected_trades:
            with st.expander(
                f"{tr.side} | {tr.strike} | Entry {tr.entry:.2f} | SL {tr.stop:.2f} | Lots {tr.lots} ({tr.qty} Qty) | Risk ₹{tr.actual_risk:,.2f} | {tr.status}",
                expanded=True,
            ):
                st.write(
                    f"**Yellow 2m:** {tr.yellow_time.strftime('%H:%M')} • "
                    f"**Entry 2m:** {tr.entry_time.strftime('%H:%M')} • "
                    f"**Risk/Pt:** {tr.risk_pts:.2f} • "
                    f"**Purchase Value:** ₹{tr.purchase_value:,.2f} • "
                    f"**Highest Target Reached:** {tr.highest_reached_label}"
                )
                t_rows = [
                    {
                        "Target": tl.label,
                        "R Multiple": f"{tl.r_multiple}R",
                        "Target Price (₹)": tl.price,
                        "Target Profit (₹)": f"+₹{tl.profit:,.2f}",
                        "Reached": "YES" if tl.reached else "NO",
                    }
                    for tl in tr.targets
                ]
                st.dataframe(t_rows, use_container_width=True)

    st.subheader("Date-Wise Scanner (CE + PE)")
    st.dataframe(date_wise_rows, use_container_width=True)

    st.subheader(f"Strike Scanner (2-Min | ₹{price_min:.0f}–₹{price_max:.0f}) — {selected_date.strftime('%Y-%m-%d')}")
    st.dataframe(selected_scanner, use_container_width=True)


if __name__ == "__main__":
    main()
