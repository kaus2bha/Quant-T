from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
import polars as pl
from loguru import logger

from quant_t.backtesting.metrics import BacktestAnalyzer
from quant_t.core.event_bus import EventBus
from quant_t.core.events import Instrument, InstrumentType
from quant_t.data.replay_feed import HistoricalReplayFeed
from quant_t.execution.sim_broker import SimulatedBroker
from quant_t.features.engine import StreamingFeatureEngine
from quant_t.risk.risk_manager import RiskConfig, RiskManager
from quant_t.strategies.vwap_momentum import VWAPMomentumStrategy


def generate_sample_nifty_data(output_path: Path, days: int = 10) -> None:
    """Generates realistic 1-minute NIFTY Futures OHLCV + OI bars (09:15 to 15:29 IST)."""
    rng = np.random.default_rng(42)
    rows = []
    price = 24200.0
    oi = 12_500_000
    start_day = datetime(2026, 11, 16, 3, 45, tzinfo=timezone.utc)  # 09:15 IST

    for d in range(days):
        day_start = start_day + timedelta(days=d)
        if day_start.weekday() >= 5:  # Skip weekends
            continue
        drift = rng.choice([-0.08, 0.0, 0.09])
        for m in range(375):  # 375 minutes in NSE session (09:15 to 15:30)
            ts = day_start + timedelta(minutes=m)
            shock = rng.normal(drift, 4.5)
            o = price
            c = round(o + shock, 2)
            h = round(max(o, c) + abs(rng.normal(0, 2.5)), 2)
            l = round(min(o, c) - abs(rng.normal(0, 2.5)), 2)
            vol = int(rng.integers(15_000, 95_000))
            oi = max(5_000_000, oi + int(rng.integers(-25_000, 30_000)))
            rows.append((ts, o, h, l, c, vol, oi))
            price = c

    df = pl.DataFrame(
        rows,
        schema=["timestamp", "open", "high", "low", "close", "volume", "oi"],
        orient="row",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.write_parquet(output_path)


def main() -> None:
    sample_file = Path("data/raw/nifty_fut_sample.parquet")
    if not sample_file.exists():
        generate_sample_nifty_data(sample_file, days=14)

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

    # 1. Register Broker FIRST so latest_market is always up-to-date on every MarketEvent
    SimulatedBroker(
        bus=bus,
        instruments={nifty_fut.canonical_id: nifty_fut},
        initial_capital=initial_capital,
    )

    # 2. Register Feature Engine, Strategy, Risk Manager, and Analyzer
    StreamingFeatureEngine(bus=bus, fast_span=9, slow_span=21)
    VWAPMomentumStrategy("vwap_mom_v1", bus=bus, instrument_id=nifty_fut.canonical_id)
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

    # 3. Run historical replay
    feed = HistoricalReplayFeed(
        bus=bus, instrument_id=nifty_fut.canonical_id, file_path=sample_file
    )
    bars_processed = feed.run()

    logger.info(f"Backtest finished | Bars processed: {bars_processed}")
    for k, v in analyzer.summary().items():
        print(f"  {k:<20}: {v}")


if __name__ == "__main__":
    main()