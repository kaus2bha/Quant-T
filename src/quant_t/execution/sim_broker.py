from typing import Dict
from loguru import logger
from quant_t.core.event_bus import EventBus
from quant_t.core.events import FillEvent, Instrument, MarketEvent, OrderEvent
from quant_t.execution.cost_model import NSEFnOCostModel


class SimulatedBroker:
    def __init__(
        self,
        bus: EventBus,
        instruments: Dict[str, Instrument],
        initial_capital: float = 200_000.0,
        slippage_ticks: int = 1,
    ) -> None:
        self.bus = bus
        self.instruments = instruments
        self.cash = initial_capital
        self.slippage_ticks = slippage_ticks
        self.cost_model = NSEFnOCostModel()
        self.latest_market: Dict[str, MarketEvent] = {}
        self.positions: Dict[str, int] = {}
        self.avg_entry_price: Dict[str, float] = {}

        self.bus.subscribe(MarketEvent, self.on_market_data)
        self.bus.subscribe(OrderEvent, self.on_order)

    def on_market_data(self, event: MarketEvent) -> None:
        self.latest_market[event.instrument_id] = event

    def on_order(self, order: OrderEvent) -> None:
        market = self.latest_market.get(order.instrument_id)
        inst = self.instruments.get(order.instrument_id)
        if not market or not inst:
            logger.warning(f"Rejected order {order.order_id}: missing market data or instrument metadata")
            return

        # Fill at Ask/Bid if L1 depth is present, otherwise apply tick slippage on Close
        slippage = self.slippage_ticks * inst.tick_size
        if order.side == "BUY":
            base_price = market.ask if market.ask else market.close
            fill_price = round(base_price + slippage, 2)
        else:
            base_price = market.bid if market.bid else market.close
            fill_price = max(inst.tick_size, round(base_price - slippage, 2))

        charges = self.cost_model.calculate(
            instrument_type=inst.instrument_type,
            side=order.side,
            price=fill_price,
            quantity=order.quantity,
        )

        # Update cash & net position
        signed_qty = order.quantity if order.side == "BUY" else -order.quantity
        prev_qty = self.positions.get(order.instrument_id, 0)
        new_qty = prev_qty + signed_qty

        self.cash -= (signed_qty * fill_price) + charges
        self.positions[order.instrument_id] = new_qty

        fill = FillEvent(
            timestamp_utc=market.timestamp_utc,
            order_id=order.order_id,
            instrument_id=order.instrument_id,
            side=order.side,
            filled_qty=order.quantity,
            fill_price=fill_price,
            total_charges=charges,
            slippage=round(slippage * order.quantity, 2),
        )
        logger.info(
            f"FILL | {fill.timestamp_utc.isoformat()} | {fill.side} {fill.filled_qty} "
            f"{fill.instrument_id} @ ₹{fill.fill_price} | Charges: ₹{fill.total_charges}"
        )
        self.bus.publish(fill)