from dataclasses import dataclass
from typing import Literal
from quant_t.core.events import InstrumentType


@dataclass
class NSEFnOCostModel:
    """Calculates realistic NSE F&O statutory charges and brokerage in INR."""
    brokerage_per_order: float = 20.0

    def calculate(
        self,
        instrument_type: InstrumentType,
        side: Literal["BUY", "SELL"],
        price: float,
        quantity: int,
    ) -> float:
        turnover = price * quantity
        brokerage = self.brokerage_per_order

        # STT applies only on SELL side for Options & Futures
        stt = 0.0
        if side == "SELL":
            if instrument_type in (InstrumentType.CE, InstrumentType.PE):
                stt = turnover * 0.001       # 0.1% on option premium
            elif instrument_type == InstrumentType.FUT:
                stt = turnover * 0.0002      # 0.02% on futures turnover

        # Exchange transaction charges (approx NSE rates)
        exch_rate = 0.0003503 if instrument_type in (InstrumentType.CE, InstrumentType.PE) else 0.0000173
        exchange_charges = turnover * exch_rate

        # SEBI turnover fees (₹10 per crore)
        sebi_charges = turnover * 0.000001

        # Stamp duty applies only on BUY side
        stamp_duty = 0.0
        if side == "BUY":
            stamp_rate = 0.00003 if instrument_type in (InstrumentType.CE, InstrumentType.PE) else 0.00002
            stamp_duty = turnover * stamp_rate

        gst = 0.18 * (brokerage + exchange_charges + sebi_charges)
        return round(brokerage + stt + exchange_charges + sebi_charges + stamp_duty + gst, 2)