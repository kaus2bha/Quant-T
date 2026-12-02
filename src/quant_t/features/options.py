import math
from dataclasses import dataclass
from scipy.stats import norm
from quant_t.core.events import Instrument, InstrumentType


@dataclass(frozen=True)
class OptionGreeks:
    price: float
    delta: float
    gamma: float
    theta_daily: float
    vega: float


class Black76Calculator:
    """Computes European option theoretical price and Greeks using the Black-76 forward model."""

    @staticmethod
    def greeks(
        futures_price: float,
        strike: float,
        time_to_expiry_years: float,
        risk_free_rate: float,
        iv: float,
        option_type: InstrumentType,
    ) -> OptionGreeks:
        t = max(time_to_expiry_years, 1e-6)
        vol = max(iv, 1e-4)
        sqrt_t = math.sqrt(t)
        df = math.exp(-risk_free_rate * t)

        d1 = (math.log(futures_price / strike) + 0.5 * (vol**2) * t) / (vol * sqrt_t)
        d2 = d1 - vol * sqrt_t

        nd1 = norm.cdf(d1)
        nd2 = norm.cdf(d2)
        n_minus_d1 = norm.cdf(-d1)
        n_minus_d2 = norm.cdf(-d2)
        pdf_d1 = norm.pdf(d1)

        if option_type == InstrumentType.CE:
            price = df * (futures_price * nd1 - strike * nd2)
            delta = df * nd1
            theta_annual = (
                -(futures_price * df * pdf_d1 * vol) / (2 * sqrt_t)
                - risk_free_rate * strike * df * nd2
                + risk_free_rate * futures_price * df * nd1
            )
        else:
            price = df * (strike * n_minus_d2 - futures_price * n_minus_d1)
            delta = -df * n_minus_d1
            theta_annual = (
                -(futures_price * df * pdf_d1 * vol) / (2 * sqrt_t)
                + risk_free_rate * strike * df * n_minus_d2
                - risk_free_rate * futures_price * df * n_minus_d1
            )

        gamma = (df * pdf_d1) / (futures_price * vol * sqrt_t)
        vega = futures_price * df * pdf_d1 * sqrt_t / 100.0  # Per 1% IV change

        return OptionGreeks(
            price=round(price, 2),
            delta=round(delta, 4),
            gamma=round(gamma, 6),
            theta_daily=round(theta_annual / 365.0, 2),
            vega=round(vega, 2),
        )


class OptionStrikeResolver:
    """Resolves an underlying spot/futures price into an ATM/ITM/OTM Option Instrument."""

    @staticmethod
    def resolve_strike(
        underlying_price: float,
        direction: str,
        step: int = 50,
        moneyness_offset: int = 0,
    ) -> float:
        """
        moneyness_offset:
          0  -> ATM
         -1  -> 1 strike ITM (recommended for intraday option buying to reduce Theta decay)
         +1  -> 1 strike OTM
        """
        atm = round(underlying_price / step) * step
        if direction == "LONG":
            return float(atm + (moneyness_offset * step))
        return float(atm - (moneyness_offset * step))

    @classmethod
    def build_contract(
        cls,
        symbol: str,
        expiry: str,
        underlying_price: float,
        direction: str,
        lot_size: int = 65,
        freeze_qty: int = 1755,
        step: int = 50,
        moneyness_offset: int = -1,
    ) -> Instrument:
        opt_type = InstrumentType.CE if direction == "LONG" else InstrumentType.PE
        strike = cls.resolve_strike(underlying_price, direction, step, moneyness_offset)
        return Instrument(
            symbol=symbol,
            exchange="NFO",
            instrument_type=opt_type,
            expiry=expiry,
            strike=strike,
            lot_size=lot_size,
            freeze_qty=freeze_qty,
        )