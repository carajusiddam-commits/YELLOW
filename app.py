# --- Replace Section 1 strategy engine in app.py with Yellow Candle (2m, 1 entry/day) ---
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
    max_consecutive_same_side: int = 1
    timeframe_minutes: int = YELLOW_TIMEFRAME_MINUTES
    mintick: float = 0.05


def _is_yellow_candle(c: Candle, rules: Rules) -> bool:
    pts = c.high - c.low
    if pts <= 0.0 or not (rules.min_candle_pts - EPS <= pts <= rules.max_candle_pts + EPS):
        return False
    if rules.require_green_candle and not (c.close > c.open + EPS):
        return False
    top_body = max(c.open, c.close)
    bot_body = min(c.open, c.close)
    up_wick = max(0.0, c.high - top_body)
    dn_wick = max(0.0, bot_body - c.low)
    wick_tol = max(rules.mintick, rules.max_wick_tolerance_pts)
    return (up_wick <= wick_tol + EPS) or (dn_wick <= wick_tol + EPS)


def run_strike(
    candles: list,
    prev_day: tuple,
    rules: Rules,
    strike: str = "",
    side: str = "",
    unfinished_from: datetime | None = None,
) -> list:
    # Strictly 2-minute candles and at most 1 entry per day on this strike
    two_min_candles = group([Candle(c.time, c.open, c.high, c.low, c.close) for c in candles], YELLOW_TIMEFRAME_MINUTES)
    yellow_high = None
    yellow_low = None
    yellow_idx = None

    for i, c in enumerate(two_min_candles):
        if yellow_high is None:
            if rules.price_min <= c.close <= rules.price_max and _is_yellow_candle(c, rules):
                yellow_high = c.high
                yellow_low = c.low
                yellow_idx = i
            continue

        if i > yellow_idx and c.high > yellow_high + EPS:
            if unfinished_from is not None and c.time >= unfinished_from:
                break
            entry = round(yellow_high + rules.mintick, 2)
            stop = round(yellow_low, 2)
            if not (rules.price_min <= entry <= rules.price_max) or entry <= stop + EPS:
                break
            risk = entry - stop
            lots = max(1, int(round(rules.risk_per_trade / (risk * rules.lot_size))))
            qty = lots * rules.lot_size
            target = round(entry + (rules.target_amount / qty), 2)

            trade = Trade(
                strike=strike,
                side=side,
                mode="YELLOW 2M (1/DAY)",
                entry_time=c.time,
                entry=entry,
                stop=stop,
                target=target,
                lots=lots,
                qty=qty,
                tags="YELLOW CANDLE",
            )

            # Evaluate subsequent 2m bars for SL / Target exit; stop taking new entries today
            for later in two_min_candles[i + 1 :]:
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
                if two_min_candles:
                    trade.pnl = round((two_min_candles[-1].close - trade.entry) * trade.qty, 2)

            return [trade]

    return []


def scan_day(strikes: dict, rules: Rules) -> list:
    found = []
    for label, (side, prev_day, candles, unfinished_from) in strikes.items():
        found += run_strike(candles, prev_day, rules, label, side, unfinished_from)
    # Daily 1-entry-only selection across scanned options
    ordered = sorted(found, key=lambda t: (t.entry_time, (t.entry - t.stop)))
    return ordered[:1]
