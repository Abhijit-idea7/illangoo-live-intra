# =============================================================================
# config_live.py — Configuration for S6 Live Trading Engine
# =============================================================================
# When running via GitHub Actions the API key is injected from GitHub Secrets
# (never stored in code). See .github/workflows/live_trading.yml.
# For local runs: copy .env.example → .env and fill in your key.
# =============================================================================

import os
from dotenv import load_dotenv

load_dotenv()   # no-op when env vars are already set (e.g. GitHub Actions)

# ── Trading universe ───────────────────────────────────────────────────────
# S6 stocks: PF > 2.0 and MaxDD < 5% in 60-day backtest.
# RELIANCE / KOTAKBANK / WIPRO dropped — consistently unprofitable on S6.
SYMBOLS = ["HDFCBANK", "LT", "AXISBANK"]

# ── Position sizing ────────────────────────────────────────────────────────
# Fixed ₹1,00,000 trade value per entry (NOT risk-based).
# qty = int(POSITION_BUDGET / entry_price)
# With Zerodha MIS ~20% margin: actual margin blocked ≈ ₹20,000 per trade.
POSITION_BUDGET = 100_000           # INR per trade

MAX_TRADES_DAY  = 2                 # Max entries per symbol per day

# ── Market timing (IST) ────────────────────────────────────────────────────
TIMEZONE        = "Asia/Kolkata"
MARKET_OPEN     = "09:15"
MARKET_CLOSE    = "15:30"

# GitHub Actions has a 6-hour job limit.
# Workflow triggered at 09:10 IST  →  hard limit at 15:10 IST.
# Force exit at 15:05 to allow the script to close cleanly before GitHub kills the job.
FORCE_EXIT_TIME = "15:05"

# ── Stocksdeveloper → Zerodha API ─────────────────────────────────────────
SDAPI_URL     = "https://tv.stocksdeveloper.in/"
SDAPI_KEY     = os.getenv("STOCKSDEVELOPER_API_KEY")
SDAPI_ACCOUNT = os.getenv("STOCKSDEVELOPER_ACCOUNT", "AbhiZerodha")

if not SDAPI_KEY:
    raise EnvironmentError(
        "STOCKSDEVELOPER_API_KEY is not set.\n"
        "  → GitHub Actions: add it as a repository Secret.\n"
        "  → Local run: copy .env.example to .env and fill in the key."
    )

# ── Trade mode ─────────────────────────────────────────────────────────────
# Set by the GitHub Actions workflow env block (TRADE_MODE: LIVE).
# Defaults to PAPER for any accidental local runs without a .env file.
TRADE_MODE    = os.getenv("TRADE_MODE", "PAPER")

# ── File paths ─────────────────────────────────────────────────────────────
STATE_FILE    = "state/positions.json"
LOG_DIR       = "logs"
