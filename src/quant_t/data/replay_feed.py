from datetime import timezone
from pathlib import Path
import polars as pl
from loguru import logger
from quant_t.core.event_bus import EventBus
from quant_t.core.events import MarketEvent


class HistoricalReplayFeed:
    def __init__(self, bus: EventBus, instrument_id: str, file_path: str | Path) -> None:
        self.bus = bus
        self.instrument_id = instrument_id
        self.file_path = Path(file_path)

    def load(self) -> pl.DataFrame:
        if self.file_path.suffix == ".parquet":
            df = pl.read_parquet(self.file_path)
        elif self.file_path.suffix == ".csv":
            df = pl.read_csv(self.file_path, try_parse_dates=True)
        else:
            raise ValueError(f"Unsupported file format: {self.file_path.suffix}")

        # Normalize columns, deduplicate, and sort chronologically
        df = (
            df.rename({c: c.lower().strip() for c in df.columns})
            .unique(subset=["timestamp"], keep="last")
            .sort("timestamp")
        )
        if "oi" not in df.columns:
            df = df.with_columns(pl.lit(0).alias("oi"))

        logger.info(f"Loaded {len(df)} bars for {self.instrument_id} from {self.file_path.name}")
        return df

    def run(self) -> int:
        df = self.load()
        count = 0
        for row in df.iter_rows(named=True):
            ts = row["timestamp"]
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            else:
                ts = ts.astimezone(timezone.utc)

            event = MarketEvent(
                timestamp_utc=ts,
                instrument_id=self.instrument_id,
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=int(row["volume"]),
                oi=int(row["oi"]),
            )
            self.bus.publish(event)
            count += 1
        return count