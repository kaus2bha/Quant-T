# src/quant_t/strategies/base.py
from abc import ABC, abstractmethod
from quant_t.core.event_bus import EventBus
from quant_t.core.events import FillEvent, MarketEvent, SignalEvent


class BaseStrategy(ABC):
    def __init__(self, strategy_id: str, bus: EventBus) -> None:
        self.strategy_id = strategy_id
        self.bus = bus
        self.bus.subscribe(MarketEvent, self.on_bar)
        self.bus.subscribe(FillEvent, self.on_fill)

    @abstractmethod
    def on_bar(self, event: MarketEvent) -> None:
        """Called on every new incoming bar/tick."""

    def on_fill(self, event: FillEvent) -> None:
        """Optional hook to update internal strategy position state."""

    def emit_signal(self, signal: SignalEvent) -> None:
        self.bus.publish(signal)