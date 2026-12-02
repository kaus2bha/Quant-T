from dataclasses import dataclass
from datetime import date, time, timedelta, timezone
from typing import Dict
import uuid
from loguru import logger
from quant_t.core.event_bus import EventBus
from quant_t.core.events import (
    FillEvent,
    Instrument,
    MarketEvent,
    OrderEvent,
    SignalEvent,
)

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass
class RiskConfig:
    initial_capital: float = 200_000.0
    max_capital_per_trade_pct: float = 0.25   # Max 25% of capital deployed per trade
    max_daily_loss_pct: float = 0.02          # 2% daily kill-switch
    max_trades_per_day: int = 3               # Cap entries at 3 setups per session
    no_new_entries_after: time = time(15, 0)  # 15:00 IST
    square_off_time: time = time(15, 15)      # 15:15 IST


class RiskManager:
    def __init__(
        self,
        bus: EventBus,
        instruments: Dict[str, Instrument],
        config: RiskConfig | None = None,
    ) -> None:
        self.bus = bus
        self.instruments = instruments
        self.config = config or RiskConfig()

        self.positions: Dict[str, int] = {}
        self.entry_prices: Dict[str, float] = {}
        self.latest_prices: Dict[str, float] = {}

        self.current_day: date | None = None
        self.day_start_equity: float = self.config.initial_capital
        self.realized_pnl: float = 0.0
        self.daily_trades_count: int = 0
        self.kill_switch_active: bool = False

        self.bus.subscribe(MarketEvent, self.on_market_event)
        self.bus.subscribe(SignalEvent, self.on_signal)
        self.bus.subscribe(FillEvent, self.on_fill)

    def _unrealized_pnl(self) -> float:
        pnl = 0.0
        for inst_id, qty in self.positions.items():
            if qty != 0 and inst_id in self.latest_prices and inst_id in self.entry_prices:
                pnl += qty * (self.latest_prices[inst_id] - self.entry_prices[inst_id])
        return pnl

    def on_market_event(self, event: MarketEvent) -> None:
        self.latest_prices[event.instrument_id] = event.close
        ist_dt = event.timestamp_utc.astimezone(IST)
        ist_date = ist_dt.date()
        ist_time = ist_dt.time()

        # Reset daily counters at start of each trading day
        if self.current_day != ist_date:
            self.current_day = ist_date
            self.day_start_equity = self.config.initial_capital + self.realized_pnl
            self.daily_trades_count = 0
            self.kill_switch_active = False

        # Check Daily Drawdown Kill-Switch
        daily_pnl = self._unrealized_pnl()
        max_loss = self.day_start_equity * self.config.max_daily_loss_pct
        if not self.kill_switch_active and daily_pnl <= -max_loss:
            self.kill_switch_active = True
            logger.error(f"KILL SWITCH TRIGGERED | Daily MTM: ₹{daily_pnl:.2f} | Squaring off all positions")
            self._square_off_all(event.timestamp_utc)
            return

        # Mandatory Intraday Auto-Square-Off at 15:15 IST
        if ist_time >= self.config.square_off_time and any(q != 0 for q in self.positions.values()):
            logger.info(f"AUTO SQUARE-OFF at {ist_time} IST")
            self._square_off_all(event.timestamp_utc)

    def on_signal(self, signal: SignalEvent) -> None:
        inst = self.instruments.get(signal.instrument_id)
        price = self.latest_prices.get(signal.instrument_id)
        if not inst or not price:
            return

        ist_time = signal.timestamp_utc.astimezone(IST).time()
        current_qty = self.positions.get(signal.instrument_id, 0)

        # Handle EXIT signals anytime before close
        if signal.direction == "EXIT":
            if current_qty != 0:
                self._emit_sliced_orders(
                    timestamp_utc=signal.timestamp_utc,
                    inst=inst,
                    side="SELL" if current_qty > 0 else "BUY",
                    total_qty=abs(current_qty),
                )
            return

        # Block new entries if kill-switch active, daily trade cap reached, or past cutoff
        if (
            self.kill_switch_active
            or self.daily_trades_count >= self.config.max_trades_per_day
            or ist_time >= self.config.no_new_entries_after
        ):
            return

        # Skip if already holding a position in the same direction
        if (signal.direction == "LONG" and current_qty > 0) or (
            signal.direction == "SHORT" and current_qty < 0
        ):
            return

        # Position sizing: compute number of lots within capital budget
        budget = self.config.initial_capital * self.config.max_capital_per_trade_pct * abs(signal.strength)
        cost_per_lot = price * inst.lot_size
        lots = max(1, int(budget // cost_per_lot)) if cost_per_lot > 0 else 1
        target_qty = lots * inst.lot_size

        side = "BUY" if signal.direction == "LONG" else "SELL"
        self._emit_sliced_orders(signal.timestamp_utc, inst, side, target_qty)

    def _emit_sliced_orders(
        self, timestamp_utc, inst: Instrument, side: str, total_qty: int
    ) -> None:
        remaining = total_qty
        while remaining > 0:
            slice_qty = min(remaining, inst.freeze_qty)
            self.bus.publish(
                OrderEvent(
                    timestamp_utc=timestamp_utc,
                    order_id=str(uuid.uuid4())[:8],
                    instrument_id=inst.canonical_id,
                    side=side,  # type: ignore[arg-type]
                    quantity=slice_qty,
                )
            )
            remaining -= slice_qty

    def _square_off_all(self, timestamp_utc) -> None:
        for inst_id, qty in list(self.positions.items()):
            if qty != 0 and inst_id in self.instruments:
                self._emit_sliced_orders(
                    timestamp_utc=timestamp_utc,
                    inst=self.instruments[inst_id],
                    side="SELL" if qty > 0 else "BUY",
                    total_qty=abs(qty),
                )

    def on_fill(self, fill: FillEvent) -> None:
        prev_qty = self.positions.get(fill.instrument_id, 0)
        signed_qty = fill.filled_qty if fill.side == "BUY" else -fill.filled_qty
        new_qty = prev_qty + signed_qty

        if prev_qty == 0 and new_qty != 0:
            self.entry_prices[fill.instrument_id] = fill.fill_price
            self.daily_trades_count += 1
        elif new_qty == 0:
            entry = self.entry_prices.pop(fill.instrument_id, fill.fill_price)
            self.realized_pnl += prev_qty * (fill.fill_price - entry) - fill.total_charges

        self.positions[fill.instrument_id] = new_qty