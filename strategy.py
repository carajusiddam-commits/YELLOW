"""Yellow Candle strategy rules (1 entry per day, enforced on 2-minute candles).

A candle is (time, open, high, low, close). Keeps compatibility with LEO Quanta
option scanning and trade log formatting while restricting signals to a single
daily Yellow Candle entry on 2-minute candles.
"""
from dataclasses import dataclass

EPS = 1e-9
STRATEGY_TIMEFRAME_MINUTES = 2


@dataclass(frozen=True)
class Settings:
    lot_size: int = 65
    risk_per_trade: float = 2500.0
    target_amount: float = 10000.0
    price_min: float = 50.0
    price_max: float = 350.0
    min_candle_pts: float = 2.0
    max_candle_pts: float = 25.0
    max_wick_tolerance_pts: float = 0.25
    require_green_candle: bool = True
    max_entries_per_day: int = 1
    timeframe_minutes: int = STRATEGY_TIMEFRAME_MINUTES
    mintick: float = 0.05


def is_yellow_candle(o: float, h: float, l: float, c: float, cfg: Settings) -> bool:
    """Checks for a single-sided wickless (Yellow Candle) setup within point bounds."""
    candle_pts = h - l
    if candle_pts <= 0.0:
        return False
    if not (cfg.min_candle_pts - EPS <= candle_pts <= cfg.max_candle_pts + EPS):
        return False
    if cfg.require_green_candle and not (c > o + EPS):
        return False

    body_top = max(o, c)
    body_bot = min(o, c)
    upper_wick = max(0.0, h - body_top)
    lower_wick = max(0.0, body_bot - l)
    wick_cap = max(cfg.mintick, cfg.max_wick_tolerance_pts)

    # One-side wickless condition: either upper wick or lower wick is effectively absent/negligible
    single_sided_wickless = (upper_wick <= wick_cap + EPS) or (lower_wick <= wick_cap + EPS)
    return single_sided_wickless


class StrikeEngine:
    """Evaluates Yellow Candle signals on 2-minute candles with strict 1-entry-per-day cap."""

    def __init__(self, label, side, prev_ohlc, settings: Settings):
        self.label = label
        self.side = side
        self.cfg = settings
        self.prev_ohlc = prev_ohlc

        self.time = None
        self.bar = None
        self.index = -1

        self.yellow_high = None
        self.yellow_low = None
        self.yellow_index = None

        self.trade = None
        self.closed = []
        self.entry_count = 0
        self.daily_locked = False
        self.just_entered = False

    def set_previous_day(self, ohlc):
        self.prev_ohlc = ohlc

    def _can_take_daily_entry(self) -> bool:
        cap = max(1, int(self.cfg.max_entries_per_day))
        return (not self.daily_locked) and (self.entry_count < cap)

    def update(self, bar, live=False):
        t, o, h, l, c = bar
        self.just_entered = False
        cfg = self.cfg

        if t != self.time:
            self.time = t
            self.index += 1

        self.bar = bar

        if self.trade:
            self._check_exit(bar, live)

        # Once a daily Yellow Candle entry has occurred (or closed), do not take any more entries today
        if not self._can_take_daily_entry():
            return

        # If we have a pending Yellow Candle reference, check for high breakout on subsequent candles
        if self.trade is None and self.yellow_high is not None and self.yellow_low is not None:
            if self.index > (self.yellow_index ?? self.index):
                if h > self.yellow_high + EPS:
                    entry_price = round(self.yellow_high + cfg.mintick, 2)
                    sl_price = round(self.yellow_low, 2)
                    if cfg.price_min <= entry_price <= cfg.price_max and entry_price > sl_price + EPS:
                        risk_pts = entry_price - sl_price
                        lots = max(1, int(round(cfg.risk_per_trade / (risk_pts * cfg.lot_size))))
                        qty = lots * cfg.lot_size
                        target_price = round(entry_price + (cfg.target_amount / qty), 2)
                        self.trade = {
                            "Strike": self.label,
                            "Type": self.side,
                            "Mode": "YELLOW 2M (1/DAY)",
                            "Entry Time": t,
                            "Entry": entry_price,
                            "SL": sl_price,
                            "Target": target_price,
                            "Lots": lots,
                            "Qty": qty,
                            "Tags": "YELLOW CANDLE",
                        }
                        self.entry_count += 1
                        self.daily_locked = True
                        self.just_entered = True
                        return

        # Arm on the first qualifying Yellow Candle within the configured option price range
        if self.trade is None and self.yellow_high is None:
            if cfg.price_min <= c <= cfg.price_max and is_yellow_candle(o, h, l, c, cfg):
                self.yellow_high = h
                self.yellow_low = l
                self.yellow_index = self.index

    def _check_exit(self, bar, live):
        t, _, h, l, c = bar
        trade = self.trade
        if not trade:
            return
        if t == trade["Entry Time"] and not live:
            return

        if h >= trade["Target"] - EPS:
            self.closed.append({
                **trade,
                "Exit Time": t,
                "Status": "TARGET HIT",
                "P&L (₹)": round((trade["Target"] - trade["Entry"]) * trade["Qty"]),
            })
            self.trade = None
        elif l <= trade["SL"] + EPS:
            self.closed.append({
                **trade,
                "Exit Time": t,
                "Status": "SL HIT",
                "P&L (₹)": round((trade["SL"] - trade["Entry"]) * trade["Qty"]),
            })
            self.trade = None

    def reject(self):
        if self.just_entered:
            self.entry_count = max(0, self.entry_count - 1)
            self.daily_locked = False
        self.trade = None
        self.just_entered = False

    def trades(self, live, price=None):
        rows = list(self.closed)
        if self.trade:
            running = round((price - self.trade["Entry"]) * self.trade["Qty"]) if live and price else 0
            rows.append({
                **self.trade,
                "Exit Time": "-" if live else "EOD Open",
                "Status": "OPEN" if live else "OPEN AT EOD",
                "P&L (₹)": running,
            })
        return [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()} for r in rows]


def step(engines, bars, taken, live=False):
    for engine in engines:
        engine.just_entered = False
        if engine.label in bars:
            engine.update(bars[engine.label], live)
    new = sorted((e for e in engines if e.just_entered), key=lambda e: e.trade["Entry"] - e.trade["SL"])
    for engine in new:
        key = (engine.side, engine.trade["Entry Time"])
        if key in taken:
            engine.reject()
        else:
            taken.add(key)
