from pathlib import Path
import polars as pl
import yfinance as yf
from loguru import logger


class NSEPublicDataAdapter:
    """Fetches real intraday OHLCV bars for Indian indices without API keys."""

    TICKER_MAP = {
        "NIFTY 50": "^NSEI",
        "NIFTY": "^NSEI",
        "NIFTY BANK": "^NSEBANK",
        "BANKNIFTY": "^NSEBANK",
    }

    def fetch_historical(
        self,
        symbol: str = "NIFTY 50",
        days: int = 7,
        timeframe: str = "1m",
        save_path: Path | None = None,
    ) -> pl.DataFrame:
        ticker = self.TICKER_MAP.get(symbol.upper(), symbol)
        # Yahoo Finance allows max 7d for 1m bars and 60d for 5m/15m bars
        period = f"{min(days, 7)}d" if timeframe == "1m" else f"{min(days, 60)}d"

        logger.info(f"Fetching {period} of {timeframe} real bars for {symbol} ({ticker})...")
        pdf = yf.download(ticker, period=period, interval=timeframe, progress=False)
        if pdf is None or pdf.empty:
            raise RuntimeError(f"No data returned for {symbol} ({ticker})")

        # Flatten MultiIndex columns if present in newer yfinance versions
        if hasattr(pdf.columns, "levels"):
            pdf.columns = [c[0] for c in pdf.columns]

        pdf = pdf.reset_index()
        df = pl.from_pandas(pdf)
        df = df.rename({c: c.lower().strip() for c in df.columns})

        # Normalize datetime column name ('datetime' or 'date') to 'timestamp' in UTC
        ts_col = "datetime" if "datetime" in df.columns else "date"
        df = df.rename({ts_col: "timestamp"}).with_columns(
            pl.col("timestamp").dt.convert_time_zone("UTC"),
            pl.lit(0).alias("oi"),
        )

        # Keep only valid market session rows
        df = df.select(["timestamp", "open", "high", "low", "close", "volume", "oi"]).drop_nulls()

        if save_path:
            save_path.parent.mkdir(parents=True, exist_ok=True)
            df.write_parquet(save_path)
            logger.info(f"Saved {len(df)} real bars to {save_path}")

        return df