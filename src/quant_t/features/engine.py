from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta, timezone
from typing import Dict
import numpy as np
from quant_t.core.event_bus import EventBus
from quant_t.core.events import FeatureEvent, MarketEvent

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass
class InstrumentState:
    closes: deque[float] = field(default_factory=lambda: deque(maxlen=100))
    highs: deque[float] = field(default_factory=lambda: deque(maxlen=100))
    lows: deque[float] = field(default_factory=lambda: deque(maxlen=100))
    ois: deque[int] = field(default_factory=lambda: deque(maxlen=20))
    ema_fast: float | None = None
    ema_slow: float | None = None
    # Intraday VWAP accumulators (reset daily at IST session open)
    current_ist_date: date | None = None
    cum_pv: float = 0.0
    cum_vol: int = 0


class StreamingFeatureEngine:
    def __init__(self, bus: EventBus, fast_span: int = 9, slow_span: int = 21) -> None:
        self.bus = bus
        self.alpha_fast = 2.0 / (fast_span + 1)
        self.alpha_slow = 2.0 / (slow_span + 1)
        self.states: Dict[str, InstrumentState] = {}
        self.bus.subscribe(MarketEvent, self.on_market_event)

    def on_market_event(self, event: MarketEvent) -> None:
        state = self.states.setdefault(event.instrument_id, InstrumentState())
        ist_date = event.timestamp_utc.astimezone(IST).date()

        # Reset intraday VWAP at the start of each NSE trading day
        if state.current_ist_date != ist_date:
            state.current_ist_date = ist_date
            state.cum_pv = 0.0
            state.cum_vol = 0

        effective_vol = event.volume if event.volume > 0 else 1
        typical_price = (event.high + event.low + event.close) / 3.0
        state.cum_pv += typical_price * effective_vol
        state.cum_vol += effective_vol
        vwap = state.cum_pv / state.cum_vol

        # Incremental EMAs
        state.ema_fast = (
            event.close if state.ema_fast is None
            else (event.close * self.alpha_fast) + (state.ema_fast * (1 - self.alpha_fast))
        )
        state.ema_slow = (
            event.close if state.ema_slow is None
            else (event.close * self.alpha_slow) + (state.ema_slow * (1 - self.alpha_slow))
        )

        # 14-period ATR (True Range)
        if state.closes:
            prev_close = state.closes[-1]
            tr = max(
                event.high - event.low,
                abs(event.high - prev_close),
                abs(event.low - prev_close),
            )
        else:
            tr = event.high - event.low

        state.closes.append(event.close)
        state.highs.append(event.high)
        state.lows.append(event.low)
        state.ois.append(event.oi)

        # Rolling volatility (log return std over last 20 bars)
        returns_std = 0.0
        if len(state.closes) >= 20:
            arr = np.array(list(state.closes)[-20:])
            log_rets = np.diff(np.log(arr))
            returns_std = float(np.std(log_rets))

        oi_change_pct = 0.0
        if len(state.ois) >= 2 and state.ois[-2] > 0:
            oi_change_pct = ((state.ois[-1] - state.ois[-2]) / state.ois[-2]) * 100.0

        features = {
            "vwap": round(vwap, 2),
            "vwap_dist_pct": round(((event.close - vwap) / vwap) * 100.0, 4),
            "ema_fast": round(state.ema_fast, 2),
            "ema_slow": round(state.ema_slow, 2),
            "true_range": round(tr, 2),
            "volatility_20": round(returns_std, 6),
            "oi_change_pct": round(oi_change_pct, 4),
        }

        self.bus.publish(
            FeatureEvent(
                timestamp_utc=event.timestamp_utc,
                instrument_id=event.instrument_id,
                market=event,
                features=features,
            )
        )