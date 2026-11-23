from datetime import datetime, timezone
import uuid
from quant_t.core.event_bus import EventBus
from quant_t.core.events import (
    FillEvent,
    Instrument,
    InstrumentType,
    MarketEvent,
    OrderEvent,
    SignalEvent,
)
from quant_t.execution.sim_broker import SimulatedBroker
from quant_t.strategies.base import BaseStrategy


class DummyEntryStrategy(BaseStrategy):
    def __init__(self, strategy_id: str, bus: EventBus, lot_size: int) -> None:
        super().__init__(strategy_id, bus)
        self.lot_size = lot_size
        self.entered = False

    def on_bar(self, event: MarketEvent) -> None:
        if not self.entered:
            self.entered = True
            self.emit_signal(
                SignalEvent(
                    timestamp_utc=event.timestamp_utc,
                    strategy_id=self.strategy_id,
                    instrument_id=event.instrument_id,
                    direction="LONG",
                    strength=1.0,
                )
            )


def test_end_to_end_fno_event_loop() -> None:
    bus = EventBus()
    nifty_ce = Instrument(
        symbol="NIFTY",
        exchange="NFO",
        instrument_type=InstrumentType.CE,
        expiry="2026-11-26",
        strike=24500,
        lot_size=75,
    )
    instruments = {nifty_ce.canonical_id: nifty_ce}
    broker = SimulatedBroker(bus=bus, instruments=instruments, initial_capital=100_000.0)
    DummyEntryStrategy("smoke_test", bus, lot_size=nifty_ce.lot_size)

    # Temporary Signal -> Order bridge (replaced by RiskManager in Sprint 2)
    def signal_to_order(sig: SignalEvent) -> None:
        bus.publish(
            OrderEvent(
                timestamp_utc=sig.timestamp_utc,
                order_id=str(uuid.uuid4())[:8],
                instrument_id=sig.instrument_id,
                side="BUY" if sig.direction == "LONG" else "SELL",
                quantity=75,
            )
        )

    fills: list[FillEvent] = []
    bus.subscribe(SignalEvent, signal_to_order)
    bus.subscribe(FillEvent, fills.append)

    bus.publish(
        MarketEvent(
            timestamp_utc=datetime(2026, 11, 23, 4, 0, tzinfo=timezone.utc),  # 09:30 IST
            instrument_id=nifty_ce.canonical_id,
            open=150.0,
            high=155.0,
            low=148.0,
            close=152.0,
            volume=12000,
            oi=450000,
        )
    )

    assert len(fills) == 1
    assert broker.positions[nifty_ce.canonical_id] == 75
    assert fills[0].fill_price == 152.05  # 152.0 + 1 tick (0.05) slippage
    assert fills[0].total_charges > 20.0   # Brokerage + exchange + SEBI + stamp + GST