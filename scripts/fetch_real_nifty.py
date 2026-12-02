from pathlib import Path
from quant_t.data.adapters.nse_public import NSEPublicDataAdapter

if __name__ == "__main__":
    adapter = NSEPublicDataAdapter()
    adapter.fetch_historical(
        symbol="NIFTY 50",
        days=7,
        timeframe="1m",
        save_path=Path("data/raw/nifty50_1m_real.parquet"),
    )
    adapter.fetch_historical(
        symbol="NIFTY 50",
        days=60,
        timeframe="5m",
        save_path=Path("data/raw/nifty50_5m_real.parquet"),
    )