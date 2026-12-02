from dataclasses import dataclass
from typing import List
import numpy as np
from quant_t.core.event_bus import EventBus
from quant_t.core.events import FillEvent


@dataclass
class ClosedTrade:
    instrument_id: str
    side: str
    qty: int
    entry_price: float
    exit_price: float
    gross_pnl: float
    charges: float
    net_pnl: float


class BacktestAnalyzer:
    def __init__(self, bus: EventBus, initial_capital: float) -> None:
        self.initial_capital = initial_capital
        self.fills: List[FillEvent] = []
        self.closed_trades: List[ClosedTrade] = []
        self._open_qty: dict[str, int] = {}
        self._open_price: dict[str, float] = {}
        self._open_charges: dict[str, float] = {}
        bus.subscribe(FillEvent, self.on_fill)

    def on_fill(self, fill: FillEvent) -> None:
        self.fills.append(fill)
        inst = fill.instrument_id
        prev_qty = self._open_qty.get(inst, 0)
        signed = fill.filled_qty if fill.side == "BUY" else -fill.filled_qty
        new_qty = prev_qty + signed

        if prev_qty == 0:
            self._open_qty[inst] = new_qty
            self._open_price[inst] = fill.fill_price
            self._open_charges[inst] = fill.total_charges
        elif new_qty == 0:
            entry_p = self._open_price.pop(inst)
            entry_c = self._open_charges.pop(inst)
            self._open_qty[inst] = 0

            gross = prev_qty * (fill.fill_price - entry_p)
            total_c = round(entry_c + fill.total_charges, 2)
            net = round(gross - total_c, 2)
            self.closed_trades.append(
                ClosedTrade(
                    instrument_id=inst,
                    side="LONG" if prev_qty > 0 else "SHORT",
                    qty=abs(prev_qty),
                    entry_price=entry_p,
                    exit_price=fill.fill_price,
                    gross_pnl=round(gross, 2),
                    charges=total_c,
                    net_pnl=net,
                )
            )
        else:
            self._open_qty[inst] = new_qty

    def summary(self) -> dict:
        if not self.closed_trades:
            return {"total_trades": 0, "net_pnl": 0.0}

        pnls = np.array([t.net_pnl for t in self.closed_trades])
        charges = sum(t.charges for t in self.closed_trades)
        wins = pnls[pnls > 0]
        losses = pnls[pnls <= 0]

        equity_curve = self.initial_capital + np.cumsum(pnls)
        peaks = np.maximum.accumulate(equity_curve)
        drawdowns = (peaks - equity_curve) / peaks
        max_dd_pct = float(np.max(drawdowns) * 100.0) if len(drawdowns) else 0.0

        profit_factor = (
            float(np.sum(wins) / abs(np.sum(losses)))
            if len(losses) > 0 and np.sum(losses) != 0
            else float("inf")
        )

        return {
            "total_trades": len(self.closed_trades),
            "win_rate_pct": round((len(wins) / len(pnls)) * 100.0, 2),
            "gross_pnl": round(sum(t.gross_pnl for t in self.closed_trades), 2),
            "total_charges": round(charges, 2),
            "net_pnl": round(float(np.sum(pnls)), 2),
            "final_capital": round(float(equity_curve[-1]), 2),
            "profit_factor": round(profit_factor, 2),
            "max_drawdown_pct": round(max_dd_pct, 2),
        }