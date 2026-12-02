from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Literal, Optional


class InstrumentType(str, Enum):
    CE = "CE"
    PE = "PE"
    FUT = "FUT"
    EQ = "EQ"


@dataclass(frozen=True)
class Instrument:
    symbol: str                  # e.g., "NIFTY"
    exchange: str                # e.g., "NFO", "NSE"
    instrument_type: InstrumentType
    expiry: Optional[str] = None # YYYY-MM-DD
    strike: Optional[float] = None
    lot_size: int = 75           # Update per current NSE lot size
    tick_size: float = 0.05
    freeze_qty: int = 1800

    @property
    def canonical_id(self) -> str:
        if self.instrument_type in (InstrumentType.CE, InstrumentType.PE):
            return f"{self.symbol}|{self.expiry}|{int(self.strike)}|{self.instrument_type.value}"
        if self.instrument_type == InstrumentType.FUT:
            return f"{self.symbol}|{self.expiry}|FUT"
        return f"{self.exchange}:{self.symbol}"


@dataclass(frozen=True)
class MarketEvent:
    timestamp_utc: datetime
    instrument_id: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    oi: int = 0
    bid: Optional[float] = None
    ask: Optional[float] = None


@dataclass(frozen=True)
class SignalEvent:
    timestamp_utc: datetime
    strategy_id: str
    instrument_id: str
    direction: Literal["LONG", "SHORT", "EXIT"]
    strength: float              # -1.0 to +1.0
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class OrderEvent:
    timestamp_utc: datetime
    order_id: str
    instrument_id: str
    side: Literal["BUY", "SELL"]
    quantity: int
    order_type: Literal["MARKET", "LIMIT"] = "MARKET"
    limit_price: Optional[float] = None


@dataclass(frozen=True)
class FillEvent:
    timestamp_utc: datetime
    order_id: str
    instrument_id: str
    side: Literal["BUY", "SELL"]
    filled_qty: int
    fill_price: float
    total_charges: float
    slippage: float
    
    
@dataclass(frozen=True)
class FeatureEvent:
    timestamp_utc: datetime
    instrument_id: str
    market: MarketEvent
    features: dict[str, float]