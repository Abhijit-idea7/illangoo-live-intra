# =============================================================================
# position_tracker.py — Intraday state management
# =============================================================================
# Persists open positions, daily trade counts, and acted signal bars to a
# JSON file so the engine survives restarts within the same trading day.
#
# State structure
# ---------------
# {
#   "date"           : "2025-04-21",
#   "positions"      : {
#       "HDFCBANK"   : {
#           "direction"   : "LONG",
#           "entry_price" : 1685.50,
#           "entry_time"  : "2025-04-21 10:15:00+05:30",
#           "sl_price"    : 1670.00,
#           "target_price": 1712.00,
#           "qty"         : 59,
#           "status"      : "OPEN"  | "CLOSED",
#           "exit_price"  : null,
#           "exit_reason" : null,   # "SL" | "TARGET" | "TIME_EXIT"
#           "exit_time"   : null,
#           "pnl"         : null
#       }
#   },
#   "trades_today"   : {"HDFCBANK": 1, "LT": 0, "AXISBANK": 0},
#   "acted_bars"     : {"HDFCBANK": [45], "LT": [], "AXISBANK": []},
#   "last_bar_count" : {"HDFCBANK": 52,  "LT": 52, "AXISBANK": 52}
# }
# =============================================================================

import json
import os
from datetime import date

import pandas as pd
from config_live import STATE_FILE, SYMBOLS


def _empty_state() -> dict:
    return {
        "date"          : str(date.today()),
        "positions"     : {},
        "trades_today"  : {s: 0 for s in SYMBOLS},
        "acted_bars"    : {s: [] for s in SYMBOLS},
        "last_bar_count": {s: 0 for s in SYMBOLS},
    }


def load() -> dict:
    """
    Load state from disk.
    Returns a fresh empty state if no file exists or the date has changed
    (i.e. a new trading day has started).
    """
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)

    if not os.path.exists(STATE_FILE):
        return _empty_state()

    try:
        with open(STATE_FILE) as f:
            state = json.load(f)
    except (json.JSONDecodeError, OSError):
        return _empty_state()

    # New trading day → reset everything
    if state.get("date") != str(date.today()):
        return _empty_state()

    # Ensure all current symbols exist (safe if SYMBOLS list was changed)
    for s in SYMBOLS:
        state["trades_today"].setdefault(s, 0)
        state["acted_bars"].setdefault(s, [])
        state["last_bar_count"].setdefault(s, 0)

    return state


def save(state: dict) -> None:
    """Persist state to disk (atomic-ish via write + replace)."""
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2, default=str)
    os.replace(tmp, STATE_FILE)


# ---------------------------------------------------------------------------
# Position helpers
# ---------------------------------------------------------------------------

def has_open_position(state: dict, symbol: str) -> bool:
    pos = state["positions"].get(symbol)
    return pos is not None and pos.get("status") == "OPEN"


def open_position(
    state       : dict,
    symbol      : str,
    direction   : str,
    entry_price : float,
    sl_price    : float,
    target_price: float,
    qty         : int,
) -> None:
    """Record a new open position and increment trade count."""
    state["positions"][symbol] = {
        "direction"   : direction,
        "entry_price" : entry_price,
        "entry_time"  : str(pd.Timestamp.now(tz="Asia/Kolkata")),
        "sl_price"    : sl_price,
        "target_price": target_price,
        "qty"         : qty,
        "status"      : "OPEN",
        "exit_price"  : None,
        "exit_reason" : None,
        "exit_time"   : None,
        "pnl"         : None,
    }
    state["trades_today"][symbol] = state["trades_today"].get(symbol, 0) + 1


def close_position(
    state      : dict,
    symbol     : str,
    exit_price : float,
    reason     : str,           # "SL" | "TARGET" | "TIME_EXIT"
) -> None:
    """Mark an open position as closed and compute realised P&L."""
    pos = state["positions"].get(symbol)
    if pos is None or pos.get("status") != "OPEN":
        return

    pos["status"]     = "CLOSED"
    pos["exit_price"] = exit_price
    pos["exit_reason"]= reason
    pos["exit_time"]  = str(pd.Timestamp.now(tz="Asia/Kolkata"))

    if exit_price and exit_price > 0:
        if pos["direction"] == "LONG":
            pos["pnl"] = round((exit_price - pos["entry_price"]) * pos["qty"], 2)
        else:
            pos["pnl"] = round((pos["entry_price"] - exit_price) * pos["qty"], 2)
