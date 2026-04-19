# =============================================================================
# s6_signal.py — S6 Retracement Re-Entry signal detection (live version)
# =============================================================================
# Mirrors the backtest S6 logic exactly (same parameters, same Fibonacci
# zones, same EMA 200 filter, same look-ahead fix).
#
# Key difference from backtest:
#   In backtest : generate_signals() scans the full day and returns all signals
#   In live     : detect_new_signal() is called every 2min; it only looks at
#                 bars that are NEW since the last cycle and not already acted on.
#
# Entry timing:
#   Signal fires at bar i  →  entry placed NOW (market order)
#   This mirrors "entry at bar i+1 open" in the backtest, because when we
#   detect signal at the just-completed bar i, the next bar (i+1) is just
#   opening and we fill at approximately its open price.
#
# Staleness guard (MAX_STALENESS = 2 bars):
#   If the script was delayed, we will never enter on signals older than
#   2 bars — stale entries are high-risk and not expected by the strategy.
# =============================================================================

from __future__ import annotations
from typing import Optional
import pandas as pd

from indicators_live import (
    ema,
    find_swing_highs, find_swing_lows,
    classify_trend,
    fib_retracement, fib_retracement_up,
)
from config_live import POSITION_BUDGET

# ── Strategy parameters (must match backtest s6_retracement_reentry.py) ────
SWING_LOOKBACK  = 5
EMA_PERIOD      = 200
MIN_BARS        = 35
FIB_ZONE_LOW    = 0.50
FIB_ZONE_HIGH   = 0.618
FIB_SL          = 0.786
MAX_SIGNALS     = 2             # max entries per day (enforced by caller)
MAX_STALENESS   = 2             # skip signals older than this many bars


def detect_new_signal(
    df_day: pd.DataFrame,
    acted_bars: set,
    last_bar_count: int,
) -> Optional[dict]:
    """
    Scan today's completed 2m bars for a fresh S6 signal.

    Parameters
    ----------
    df_day         : today's reset-indexed 2m DataFrame
                     (columns: index, Open, High, Low, Close, Volume)
    acted_bars     : integer bar indices already acted on today
    last_bar_count : len(df_day) from the previous cycle

    Returns
    -------
    dict  — signal details + quantity, if a fresh signal exists
    None  — no actionable signal this cycle

    Signal dict keys
    ----------------
    bar_index, bar_time, direction, entry_ref,
    sl_price, target_price, qty
    """
    n = len(df_day)
    if n < MIN_BARS + 2:
        return None

    # ── Window of bars to check ───────────────────────────────────────────
    # Only check bars that are new since the last cycle, but cap staleness
    # so we don't enter on signals that are too old.
    #   max_signal_bar = n - 2  (second-to-last completed bar; entry at n-1 open = NOW)
    #   min_signal_bar = largest of:
    #     (a) last_bar_count - 1  (start from where we left off)
    #     (b) n - MAX_STALENESS - 1  (never more than 2 bars stale)
    #     (c) MIN_BARS             (need enough bars for EMA/swings)
    max_signal_bar = n - 2
    min_signal_bar = max(last_bar_count - 1, n - MAX_STALENESS - 1, MIN_BARS)

    if min_signal_bar > max_signal_bar:
        return None     # no new bars to check

    # ── Compute indicators once for the full day ───────────────────────────
    close   = df_day["Close"]
    open_   = df_day["Open"]
    ema200  = ema(close, EMA_PERIOD)
    sh_mask = find_swing_highs(df_day, SWING_LOOKBACK)
    sl_mask = find_swing_lows(df_day,  SWING_LOOKBACK)

    new_signals = []

    for i in range(min_signal_bar, max_signal_bar + 1):

        if i in acted_bars:
            continue                # already entered on this bar

        # ── Look-ahead fix: only use swings confirmed SWING_LOOKBACK bars ago
        confirmed_by = i - SWING_LOOKBACK
        if confirmed_by < 0:
            continue

        sub_sh = df_day.loc[sh_mask & (df_day.index <= confirmed_by), "High"].values
        sub_sl = df_day.loc[sl_mask & (df_day.index <= confirmed_by), "Low"].values

        if len(sub_sh) < 2 or len(sub_sl) < 2:
            continue

        trend          = classify_trend(list(sub_sh), list(sub_sl))
        cur_close      = close.iloc[i]
        cur_open       = open_.iloc[i]
        cur_ema        = ema200.iloc[i]
        bullish_candle = cur_close > cur_open
        bearish_candle = cur_close < cur_open

        signal = None

        # ── DOWNTREND: Short on Fibonacci bounce (50–61.8%) ───────────────
        if trend == "DOWN" and cur_close < cur_ema:
            sh = sub_sh[-1]
            sl = sub_sl[-1]
            if sh <= sl:
                continue
            fibs    = fib_retracement_up(sh, sl)
            zone_lo = fibs[FIB_ZONE_LOW]
            zone_hi = fibs[FIB_ZONE_HIGH]
            sl_fib  = fibs[FIB_SL]
            target  = sl

            if zone_lo <= cur_close <= zone_hi and bearish_candle:
                risk = sl_fib - cur_close
                if 0 < risk < cur_close * 0.03:
                    signal = {
                        "bar_index"   : i,
                        "bar_time"    : str(df_day["index"].iloc[i]),
                        "direction"   : "SHORT",
                        "entry_ref"   : cur_close,
                        "sl_price"    : round(sl_fib * 1.002, 2),
                        "target_price": round(target * 0.998, 2),
                    }

        # ── UPTREND: Long on Fibonacci pullback (50–61.8%) ────────────────
        elif trend == "UP" and cur_close > cur_ema:
            sh = sub_sh[-1]
            sl = sub_sl[-1]
            if sh <= sl:
                continue
            fibs    = fib_retracement(sl, sh)
            zone_hi = fibs[FIB_ZONE_LOW]
            zone_lo = fibs[FIB_ZONE_HIGH]
            sl_fib  = fibs[FIB_SL]
            target  = sh

            if zone_lo <= cur_close <= zone_hi and bullish_candle:
                risk = cur_close - sl_fib
                if 0 < risk < cur_close * 0.03:
                    signal = {
                        "bar_index"   : i,
                        "bar_time"    : str(df_day["index"].iloc[i]),
                        "direction"   : "LONG",
                        "entry_ref"   : cur_close,
                        "sl_price"    : round(sl_fib * 0.998, 2),
                        "target_price": round(target * 1.002, 2),
                    }

        if signal:
            new_signals.append(signal)
            if len(new_signals) >= MAX_SIGNALS:
                break

    if not new_signals:
        return None

    # Return most recent unacted signal
    # Position size: fixed ₹1,00,000 trade value (qty = budget / price)
    sig = new_signals[-1]
    sig["qty"] = max(int(POSITION_BUDGET / sig["entry_ref"]), 1)
    return sig
