#!/usr/bin/env python3
# =============================================================================
# run_live.py — S6 Live Trading Engine
# =============================================================================
# Runs every 2 minutes from market open to 15:20 IST.
# Trades S6 (Fibonacci Retracement Re-Entry) on HDFCBANK, LT, AXISBANK.
# Orders routed via Stocksdeveloper webhook → Zerodha MIS.
#
# Usage
# -----
#   python run_live.py          # PAPER mode — logs signals, no real orders
#   TRADE_MODE=LIVE python run_live.py   # or set TRADE_MODE=LIVE in .env
#
# Setup
# -----
#   1. pip install -r requirements.txt
#   2. cp .env.example .env
#   3. Fill in STOCKSDEVELOPER_API_KEY in .env
#   4. Run test_connection.py to verify API connectivity
#   5. Run in PAPER mode for a few days to validate signals
#   6. Switch TRADE_MODE=LIVE only when confident
# =============================================================================

import time
import logging
import os
from datetime import time as dtime

import pandas as pd
from colorama import Fore, Style, init as colorama_init

from config_live       import (SYMBOLS, FORCE_EXIT_TIME, TIMEZONE,
                               LOG_DIR, TRADE_MODE, MAX_TRADES_DAY,
                               POSITION_BUDGET)
from live_data         import fetch_today_2m
from s6_signal         import detect_new_signal
from broker            import place_order, square_off
from position_tracker  import (load, save,
                               has_open_position, open_position, close_position)

colorama_init(autoreset=True)

# ── Logging ────────────────────────────────────────────────────────────────
os.makedirs(LOG_DIR, exist_ok=True)
_today_str = pd.Timestamp.now(tz=TIMEZONE).strftime("%Y%m%d")
_log_path  = os.path.join(LOG_DIR, f"ilango_live_{_today_str}.log")

logging.basicConfig(
    level   = logging.INFO,
    format  = "%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt = "%H:%M:%S",
    handlers= [
        logging.FileHandler(_log_path, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("ilango_live")

# ── Timing ─────────────────────────────────────────────────────────────────
_fe_h, _fe_m = [int(x) for x in FORCE_EXIT_TIME.split(":")]
FORCE_EXIT_T  = dtime(_fe_h, _fe_m)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def ist_now() -> pd.Timestamp:
    return pd.Timestamp.now(tz=TIMEZONE)


def market_is_open() -> bool:
    t = ist_now().time()
    return dtime(9, 14) <= t <= dtime(15, 25)


def force_exit_due() -> bool:
    return ist_now().time() >= FORCE_EXIT_T


# ---------------------------------------------------------------------------
# Exit management
# ---------------------------------------------------------------------------

def check_exit(symbol: str, df_day: pd.DataFrame, state: dict) -> None:
    """
    Compare the most recently completed bar's High/Low against SL and Target.
    If either is hit → place market square-off order and update state.
    """
    if not has_open_position(state, symbol):
        return

    pos       = state["positions"][symbol]
    last_bar  = df_day.iloc[-1]
    high      = last_bar["High"]
    low       = last_bar["Low"]
    bar_time  = last_bar["index"].strftime("%H:%M")

    direction = pos["direction"]
    sl        = pos["sl_price"]
    target    = pos["target_price"]
    qty       = pos["qty"]

    hit_sl     = False
    hit_target = False
    exit_price = 0.0

    if direction == "LONG":
        if low <= sl:
            hit_sl     = True
            exit_price = sl
        elif high >= target:
            hit_target = True
            exit_price = target
    else:  # SHORT
        if high >= sl:
            hit_sl     = True
            exit_price = sl
        elif low <= target:
            hit_target = True
            exit_price = target

    if not (hit_sl or hit_target):
        return

    reason = "SL" if hit_sl else "TARGET"
    pnl_est = (
        (exit_price - pos["entry_price"]) * qty
        if direction == "LONG"
        else (pos["entry_price"] - exit_price) * qty
    )
    colour = Fore.GREEN if pnl_est >= 0 else Fore.RED

    log.info(
        f"  {colour}[{symbol}] {reason} hit @ {bar_time} "
        f"exit=₹{exit_price:.2f}  est.P&L=₹{pnl_est:,.0f}{Style.RESET_ALL}"
    )

    result = square_off(symbol, qty, direction)
    log.info(f"  [{symbol}] Square-off response: {result}")
    close_position(state, symbol, exit_price, reason)


def force_exit_all(state: dict) -> None:
    """Square off every open position at market (called at 15:20)."""
    for symbol in SYMBOLS:
        if not has_open_position(state, symbol):
            continue
        pos = state["positions"][symbol]
        qty = pos["qty"]
        log.info(
            f"  {Fore.YELLOW}[{symbol}] FORCE EXIT {pos['direction']} "
            f"{qty}× @ MARKET (15:20){Style.RESET_ALL}"
        )
        result = square_off(symbol, qty, pos["direction"])
        log.info(f"  [{symbol}] Force-exit response: {result}")
        close_position(state, symbol, 0.0, "TIME_EXIT")


# ---------------------------------------------------------------------------
# Entry management
# ---------------------------------------------------------------------------

def try_entry(symbol: str, df_day: pd.DataFrame, state: dict) -> None:
    """
    Check for a fresh S6 signal; if found and conditions allow, enter.

    Conditions to enter:
      - No open position for this symbol
      - Trades today < MAX_TRADES_DAY
      - Not past force-exit time
      - Fresh signal detected (not more than 2 bars stale)
    """
    if has_open_position(state, symbol):
        return
    if state["trades_today"].get(symbol, 0) >= MAX_TRADES_DAY:
        return
    if force_exit_due():
        return

    acted_bars     = set(state["acted_bars"].get(symbol, []))
    last_bar_count = state["last_bar_count"].get(symbol, 0)

    signal = detect_new_signal(df_day, acted_bars, last_bar_count)
    if signal is None:
        return

    # ── Signal found ───────────────────────────────────────────────────────
    direction = signal["direction"]
    entry_ref = signal["entry_ref"]
    sl        = signal["sl_price"]
    target    = signal["target_price"]
    qty       = signal["qty"]

    colour = Fore.GREEN if direction == "LONG" else Fore.RED
    trade_value = qty * entry_ref
    sl_risk     = abs(entry_ref - sl) * qty
    log.info(
        f"\n  {colour}{'─'*55}\n"
        f"  [SIGNAL] {symbol}  {direction}\n"
        f"  Bar time   : {signal['bar_time']}\n"
        f"  Entry ≈    : ₹{entry_ref:.2f}\n"
        f"  SL         : ₹{sl:.2f}\n"
        f"  Target     : ₹{target:.2f}\n"
        f"  Quantity   : {qty} shares\n"
        f"  Trade value: ₹{trade_value:,.0f}  (budget ₹{POSITION_BUDGET:,.0f})\n"
        f"  SL risk    : ₹{sl_risk:,.0f}\n"
        f"  {'─'*55}{Style.RESET_ALL}"
    )

    # ── Place entry order ──────────────────────────────────────────────────
    trade_type = "BUY" if direction == "LONG" else "SELL"
    result     = place_order(symbol, trade_type, qty)
    log.info(f"  [{symbol}] Entry order response: {result}")

    # ── Record position ────────────────────────────────────────────────────
    open_position(state, symbol, direction, entry_ref, sl, target, qty)
    state["acted_bars"].setdefault(symbol, []).append(signal["bar_index"])

    log.info(
        f"  [{symbol}] Position opened — "
        f"{direction} {qty}×  SL=₹{sl:.2f}  Target=₹{target:.2f}"
    )


# ---------------------------------------------------------------------------
# One 2-minute cycle
# ---------------------------------------------------------------------------

def run_cycle(state: dict) -> None:
    log.info(f"── {ist_now().strftime('%H:%M:%S')} ──────────────────────────────────────")

    for symbol in SYMBOLS:
        df_day = fetch_today_2m(symbol)

        if df_day.empty:
            log.warning(f"  [{symbol}] No data — skipping")
            continue

        last_ts = df_day["index"].iloc[-1].strftime("%H:%M")
        log.info(
            f"  [{symbol}]  {len(df_day)} bars  "
            f"last={last_ts}  "
            f"pos={'OPEN' if has_open_position(state, symbol) else 'flat'}  "
            f"trades={state['trades_today'].get(symbol, 0)}/{MAX_TRADES_DAY}"
        )

        # 1. Check SL / Target exits on last completed bar
        check_exit(symbol, df_day, state)

        # 2. Look for new entry signal
        try_entry(symbol, df_day, state)

        # 3. Advance bar-count tracker
        state["last_bar_count"][symbol] = len(df_day)

    save(state)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    log.info("=" * 60)
    log.info(f"  Ilango Live Engine — S6  |  {SYMBOLS}")
    log.info(f"  Mode        : {Fore.YELLOW}{TRADE_MODE}{Style.RESET_ALL}")
    log.info(f"  Trade size  : ₹{POSITION_BUDGET:,.0f} per entry")
    log.info(f"  Force exit  : {FORCE_EXIT_TIME} IST")
    log.info(f"  Max trades  : {MAX_TRADES_DAY} per symbol per day")
    log.info("=" * 60)

    if TRADE_MODE != "LIVE":
        log.info(
            f"  {Fore.YELLOW}PAPER MODE — signals are logged "
            f"but NO real orders will be placed.{Style.RESET_ALL}\n"
            f"  Set TRADE_MODE=LIVE in .env to go live."
        )

    state = load()
    log.info(
        f"  State loaded — trades today: {state['trades_today']}  "
        f"open positions: {[s for s in SYMBOLS if has_open_position(state, s)]}"
    )

    while True:
        now = ist_now()

        # ── Wait for market open ───────────────────────────────────────────
        if not market_is_open():
            log.info("Market not open — waiting 60s …")
            time.sleep(60)
            continue

        # ── Force exit at 15:20 then stop ─────────────────────────────────
        if force_exit_due():
            log.info(
                f"\n  {Fore.RED}{'─'*55}\n"
                f"  15:20 reached — squaring off all open positions\n"
                f"  {'─'*55}{Style.RESET_ALL}"
            )
            force_exit_all(state)
            save(state)

            # Print daily summary
            log.info("\n  ─── Daily Summary ───────────────────────────────")
            for sym in SYMBOLS:
                pos = state["positions"].get(sym)
                if pos:
                    pnl = pos.get("pnl")
                    log.info(
                        f"  {sym:12s}  {pos['direction']:5s}  "
                        f"{pos['exit_reason']:10s}  "
                        f"P&L=₹{pnl:,.0f}" if pnl is not None
                        else f"  {sym:12s}  (no trade)"
                    )
                else:
                    log.info(f"  {sym:12s}  no trade today")
            log.info("  Engine stopped.\n")
            break

        # ── Normal cycle ───────────────────────────────────────────────────
        try:
            run_cycle(state)
        except KeyboardInterrupt:
            log.info("Interrupted by user — squaring off open positions …")
            force_exit_all(state)
            save(state)
            break
        except Exception as exc:
            log.error(f"  [CYCLE ERROR] {exc}", exc_info=True)

        # ── Sleep until next 2-min boundary ───────────────────────────────
        # Align with :00 and :02 ... marks so fetches land just after bar close
        secs = now.second + now.microsecond / 1e6
        sleep_for = max(5, 120 - (secs % 120))
        log.info(f"  Sleeping {sleep_for:.0f}s …\n")
        time.sleep(sleep_for)


if __name__ == "__main__":
    main()
