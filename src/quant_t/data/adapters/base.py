from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from quant_t.core.event_bus import EventBus
from quant_t.core.events import Instrument


class BaseMarketAdapter(ABC):
    def __init__(self, bus: EventBus) -> None:
        self.bus = bus

    @abstractmethod
    def fetch_historical_1m(
        self,
        instrument: Instrument,
        start_dt: datetime,
        end_dt: datetime,
        save_path: Path,
    ) -> Path:
        """Downloads 1-minute OHLCV + OI bars and saves to Parquet."""

    @abstractmethod
    def start_live_stream(self, instruments: list[Instrument]) -> None:
        """Connects to broker WebSocket, aggregates ticks into 1m bars, and publishes MarketEvents."""

    @abstractmethod
    def stop_live_stream(self) -> None:
        """Cleanly disconnects WebSocket stream."""