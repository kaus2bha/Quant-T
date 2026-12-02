from datetime import time, timedelta, timezone
from quant_t.core.event_bus import EventBus
from quant_t.core.events import FeatureEvent, FillEvent, MarketEvent, SignalEvent
from quant_t.strategies.base import BaseStrategy

IST = timezone(timedelta(hours=5, minutes=30))


class VWAPMomentumStrategy(BaseStrategy):
    def __init__(
        self,
        strategy_id: str,
        bus: EventBus,
        instrument_id: str,
        vwap_buffer_pct: float = 0.08,
        min_true_range: float = 6.0,
        min_volatility_20: float = 0.00018,
        cooldown_bars: int = 10,
        min_hold_bars: int = 5,
        stop_loss_pct: float = 0.15,
        take_profit_pct: float = 0.35,
    ) -> None:
        super().__init__(strategy_id, bus)
        self.instrument_id = instrument_id
        self.vwap_buffer_pct = vwap_buffer_pct
        self.min_true_range = min_true_range
        self.min_volatility_20 = min_volatility_20
        self.cooldown_bars = cooldown_bars
        self.min_hold_bars = min_hold_bars
        self.stop_loss_pct = stop_loss_pct
        self.take_profit_pct = take_profit_pct

        self.current_position: int = 0
        self.entry_price: float | None = None
        self.bars_since_entry: int = 0
        self.bars_since_exit: int = cooldown_bars  # Ready to trade at session start
        self.pending_exit: bool = False

        self.bus.subscribe(FeatureEvent, self.on_feature)

    def on_bar(self, event: MarketEvent) -> None:
        pass

    def on_fill(self, event: FillEvent) -> None:
        if event.instrument_id != self.instrument_id:
            return
        prev_pos = self.current_position
        delta = event.filled_qty if event.side == "BUY" else -event.filled_qty
        self.current_position += delta

        if prev_pos == 0 and self.current_position != 0:
            self.entry_price = event.fill_price
            self.bars_since_entry = 0
            self.pending_exit = False
        elif prev_pos != 0 and self.current_position == 0:
            self.entry_price = None
            self.bars_since_entry = 0
            self.bars_since_exit = 0
            self.pending_exit = False

    def on_feature(self, event: FeatureEvent) -> None:
        if event.instrument_id != self.instrument_id:
            return

        # Advance bar counters
        if self.current_position != 0:
            self.bars_since_entry += 1
        else:
            self.bars_since_exit += 1

        ist_time = event.timestamp_utc.astimezone(IST).time()
        if ist_time < time(9, 30) or ist_time >= time(14, 55):
            return

        f = event.features
        close = event.market.close
        vwap_dist = f["vwap_dist_pct"]
        ema_fast = f["ema_fast"]
        ema_slow = f["ema_slow"]

        # --- EXIT MANAGEMENT (Minimum Hold + Stop-Loss / Take-Profit Thresholds) ---
        if self.current_position != 0 and self.entry_price is not None and not self.pending_exit:
            if self.current_position > 0:
                move_pct = ((close - self.entry_price) / self.entry_price) * 100.0
                trend_broken = ema_fast < ema_slow and vwap_dist < -0.02
            else:
                move_pct = ((self.entry_price - close) / self.entry_price) * 100.0
                trend_broken = ema_fast > ema_slow and vwap_dist > 0.02

            hit_stop = move_pct <= -self.stop_loss_pct
            hit_target = move_pct >= self.take_profit_pct
            confirmed_reversal = (self.bars_since_entry >= self.min_hold_bars) and trend_broken

            if hit_stop or hit_target or confirmed_reversal:
                reason = (
                    "stop_loss" if hit_stop
                    else "take_profit" if hit_target
                    else "trend_reversal"
                )
                self.pending_exit = True
                self.emit_signal(
                    SignalEvent(
                        timestamp_utc=event.timestamp_utc,
                        strategy_id=self.strategy_id,
                        instrument_id=self.instrument_id,
                        direction="EXIT",
                        strength=1.0,
                        metadata={"reason": reason, "move_pct": round(move_pct, 4)},
                    )
                )
            return

        # --- ENTRY FILTERS (Cooldown + ATR/Volatility Expansion) ---
        if self.current_position != 0 or self.bars_since_exit < self.cooldown_bars:
            return

        # Filter 1: Require real intraday volatility expansion (skip flat chop)
        if f["true_range"] < self.min_true_range or f["volatility_20"] < self.min_volatility_20:
            return

        if vwap_dist > self.vwap_buffer_pct and ema_fast > ema_slow:
            self.emit_signal(
                SignalEvent(
                    timestamp_utc=event.timestamp_utc,
                    strategy_id=self.strategy_id,
                    instrument_id=self.instrument_id,
                    direction="LONG",
                    strength=0.8,
                    metadata=f,
                )
            )
        elif vwap_dist < -self.vwap_buffer_pct and ema_fast < ema_slow:
            self.emit_signal(
                SignalEvent(
                    timestamp_utc=event.timestamp_utc,
                    strategy_id=self.strategy_id,
                    instrument_id=self.instrument_id,
                    direction="SHORT",
                    strength=0.8,
                    metadata=f,
                )
            )