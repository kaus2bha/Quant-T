from pathlib import Path
from loguru import logger

from quant_t.backtesting.metrics import BacktestAnalyzer
from quant_t.core.event_bus import EventBus
from quant_t.core.events import Instrument, InstrumentType
from quant_t.data.replay_feed import HistoricalReplayFeed
from quant_t.execution.sim_broker import SimulatedBroker
from quant_t.features.engine import StreamingFeatureEngine
from quant_t.risk.risk_manager import RiskConfig, RiskManager
from quant_t.strategies.vwap_momentum import VWAPMomentumStrategy


def main() -> None:
    real_file = Path("data/raw/nifty50_5m_real.parquet")
    if not real_file.exists():
        raise FileNotFoundError("Run scripts/fetch_real_nifty.py first.")

    # Proxy NIFTY Futures execution on real NIFTY 50 5m price action
    nifty_fut = Instrument(
        symbol="NIFTY",
        exchange="NFO",
        instrument_type=InstrumentType.FUT,
        expiry="2026-12-31",
        lot_size=65,
        freeze_qty=1755,
    )

    bus = EventBus()
    initial_capital = 300_000.0

    SimulatedBroker(
        bus=bus,
        instruments={nifty_fut.canonical_id: nifty_fut},
        initial_capital=initial_capital,
    )
    StreamingFeatureEngine(bus=bus, fast_span=9, slow_span=21)
    VWAPMomentumStrategy(
        strategy_id="vwap_mom_5m",
        bus=bus,
        instrument_id=nifty_fut.canonical_id,
        vwap_buffer_pct=0.10,
        min_true_range=15.0,
        min_volatility_20=0.0004,
        cooldown_bars=3,
        min_hold_bars=2,
        stop_loss_pct=0.25,
        take_profit_pct=0.60,
    )
    RiskManager(
        bus=bus,
        instruments={nifty_fut.canonical_id: nifty_fut},
        config=RiskConfig(
            initial_capital=initial_capital,
            max_capital_per_trade_pct=0.5,
            max_trades_per_day=3,
        ),
    )
    analyzer = BacktestAnalyzer(bus=bus, initial_capital=initial_capital)

    feed = HistoricalReplayFeed(
        bus=bus, instrument_id=nifty_fut.canonical_id, file_path=real_file
    )
    bars_processed = feed.run()

    logger.info(f"Real NIFTY 5m Backtest finished | Bars processed: {bars_processed}")
    for k, v in analyzer.summary().items():
        print(f"  {k:<20}: {v}")


if __name__ == "__main__":
    main()