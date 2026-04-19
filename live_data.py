# =============================================================================
# live_data.py — Real-time 2-minute OHLCV data from yFinance
# =============================================================================
# Fetches the current trading day's completed 2m bars for an NSE symbol.
# Uses the same source as the backtest so signals are consistent.
# =============================================================================

import pandas as pd
import yfinance as yf
from config_live import TIMEZONE, MARKET_OPEN, MARKET_CLOSE


def fetch_today_2m(symbol: str) -> pd.DataFrame:
    """
    Download completed 2m bars for today's trading session.

    Parameters
    ----------
    symbol : NSE ticker without suffix (e.g. "HDFCBANK")

    Returns
    -------
    Reset-indexed DataFrame with columns:
        index (pd.Timestamp in IST), Open, High, Low, Close, Volume

    Returns an empty DataFrame on any error.

    Notes
    -----
    yFinance "5d" period gives enough history to include today while
    staying within its 60-day / 2m limit.  We filter down to today only.
    The DataFrame is formatted identically to what the backtest engine
    passes to generate_signals(), so S6 signal detection is plug-and-play.
    """
    try:
        ticker = yf.Ticker(symbol + ".NS")
        df     = ticker.history(period="5d", interval="2m", auto_adjust=True)
    except Exception as e:
        print(f"  [DATA ERROR] {symbol}: {e}")
        return pd.DataFrame()

    if df.empty:
        return pd.DataFrame()

    # ── Normalise to IST ───────────────────────────────────────────────────
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC").tz_convert(TIMEZONE)
    else:
        df.index = df.index.tz_convert(TIMEZONE)

    df = df[["Open", "High", "Low", "Close", "Volume"]].copy()
    df.dropna(subset=["Open", "High", "Low", "Close"], inplace=True)

    # ── Keep market hours only ─────────────────────────────────────────────
    df = df.between_time(MARKET_OPEN, MARKET_CLOSE)

    # ── Today's bars only ──────────────────────────────────────────────────
    today = pd.Timestamp.now(tz=TIMEZONE).date()
    df    = df[df.index.date == today]

    if df.empty:
        return pd.DataFrame()

    # ── Reset index + rename to "index" (matches backtest signal API) ──────
    df = df.reset_index(drop=False)
    df = df.rename(columns={df.columns[0]: "index"})

    return df
