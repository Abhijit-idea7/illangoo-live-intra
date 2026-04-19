# =============================================================================
# indicators_live.py — Technical indicators needed by S6 live engine
# Subset of ilango-backtest/indicators.py; kept here so ilango-live is
# fully self-contained with no cross-folder imports.
# =============================================================================

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Moving Average
# ---------------------------------------------------------------------------

def ema(series: pd.Series, period: int) -> pd.Series:
    """Exponential Moving Average."""
    return series.ewm(span=period, adjust=False).mean()


# ---------------------------------------------------------------------------
# Swing High / Low Detection
# ---------------------------------------------------------------------------

def find_swing_highs(df: pd.DataFrame, lookback: int = 5) -> pd.Series:
    """Boolean Series — True at bars that are swing highs."""
    highs     = df["High"]
    is_swing  = pd.Series(False, index=df.index)
    for i in range(lookback, len(df) - lookback):
        window = highs.iloc[i - lookback : i + lookback + 1]
        if highs.iloc[i] == window.max():
            is_swing.iloc[i] = True
    return is_swing


def find_swing_lows(df: pd.DataFrame, lookback: int = 5) -> pd.Series:
    """Boolean Series — True at bars that are swing lows."""
    lows      = df["Low"]
    is_swing  = pd.Series(False, index=df.index)
    for i in range(lookback, len(df) - lookback):
        window = lows.iloc[i - lookback : i + lookback + 1]
        if lows.iloc[i] == window.min():
            is_swing.iloc[i] = True
    return is_swing


# ---------------------------------------------------------------------------
# Trend Classification
# ---------------------------------------------------------------------------

def classify_trend(swing_highs: list, swing_lows: list) -> str:
    """Return 'UP', 'DOWN', or 'SIDEWAYS' from last two swing highs/lows."""
    if len(swing_highs) < 2 or len(swing_lows) < 2:
        return "SIDEWAYS"
    hh = swing_highs[-1] > swing_highs[-2]
    hl = swing_lows[-1]  > swing_lows[-2]
    lh = swing_highs[-1] < swing_highs[-2]
    ll = swing_lows[-1]  < swing_lows[-2]
    if hh and hl:
        return "UP"
    if lh and ll:
        return "DOWN"
    return "SIDEWAYS"


# ---------------------------------------------------------------------------
# Fibonacci Retracement
# ---------------------------------------------------------------------------

_FIB = [0.0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0]


def fib_retracement(swing_low: float, swing_high: float) -> dict:
    """Fib levels for an upswing (pullbacks FROM high toward low)."""
    diff = swing_high - swing_low
    return {lv: round(swing_high - diff * lv, 4) for lv in _FIB}


def fib_retracement_up(swing_high: float, swing_low: float) -> dict:
    """Fib levels for a downswing (bounces FROM low toward high)."""
    diff = swing_high - swing_low
    return {lv: round(swing_low + diff * lv, 4) for lv in _FIB}


# ---------------------------------------------------------------------------
# Position Sizing
# ---------------------------------------------------------------------------

def position_size(capital: float, risk_pct: float, entry: float, sl: float) -> int:
    """Shares to trade given 2% risk model.  Returns at least 1."""
    risk_amount    = capital * risk_pct
    risk_per_share = abs(entry - sl)
    if risk_per_share == 0:
        return 0
    return max(int(risk_amount / risk_per_share), 1)
