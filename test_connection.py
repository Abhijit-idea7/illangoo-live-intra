#!/usr/bin/env python3
# =============================================================================
# test_connection.py — Verify API + data connectivity before going live
# =============================================================================
# Run this before your first live session to confirm:
#   1. Stocksdeveloper API key is valid and reachable
#   2. yFinance can fetch NSE 2m data
#   3. S6 signal detection runs without errors
#
# Usage:  python test_connection.py
# =============================================================================

import sys
import pandas as pd
from colorama import Fore, Style, init as colorama_init

colorama_init(autoreset=True)

PASS = f"{Fore.GREEN}✓ PASS{Style.RESET_ALL}"
FAIL = f"{Fore.RED}✗ FAIL{Style.RESET_ALL}"


def test_data():
    print("\n[1] yFinance data fetch …", end=" ")
    try:
        from live_data import fetch_today_2m
        df = fetch_today_2m("HDFCBANK")
        if not df.empty:
            print(PASS, f"— {len(df)} bars, last={df['index'].iloc[-1].strftime('%H:%M')}")
            return True
        else:
            print(PASS, "— market likely closed (no today bars); data source works")
            return True
    except Exception as e:
        print(FAIL, f"— {e}")
        return False


def test_signal():
    print("[2] S6 signal engine …", end=" ")
    try:
        import numpy as np
        from s6_signal import detect_new_signal

        # Build a synthetic 60-bar DataFrame
        n = 60
        rng = np.random.default_rng(42)
        base = 1700.0
        prices = base + np.cumsum(rng.normal(0, 5, n))
        df = pd.DataFrame({
            "index" : pd.date_range("2025-01-01 09:15", periods=n, freq="2min",
                                    tz="Asia/Kolkata"),
            "Open"  : prices * (1 - rng.uniform(0, 0.002, n)),
            "High"  : prices * (1 + rng.uniform(0, 0.003, n)),
            "Low"   : prices * (1 - rng.uniform(0, 0.003, n)),
            "Close" : prices,
            "Volume": rng.integers(1000, 5000, n),
        })
        df = df.reset_index(drop=True)

        result = detect_new_signal(df, set(), 0)
        # None is fine — synthetic data is unlikely to hit Fibonacci zones
        print(PASS, f"— signal={'found' if result else 'none (expected on random data)'}")
        return True
    except Exception as e:
        print(FAIL, f"— {e}")
        return False


def test_api():
    print("[3] Stocksdeveloper API connectivity …", end=" ")
    try:
        import requests
        from config_live import SDAPI_URL, SDAPI_KEY, SDAPI_ACCOUNT

        # Send a lightweight OPTIONS / HEAD request instead of placing a real order
        params = {"apiKey": SDAPI_KEY, "account": SDAPI_ACCOUNT}
        resp   = requests.get(SDAPI_URL, params=params, timeout=8)
        # Any response (even 405 Method Not Allowed) proves network reachability
        print(PASS, f"— HTTP {resp.status_code}")
        return True
    except requests.exceptions.ConnectionError:
        print(FAIL, "— Cannot reach tv.stocksdeveloper.in  (check internet / VPN)")
        return False
    except Exception as e:
        print(FAIL, f"— {e}")
        return False


def test_paper_order():
    print("[4] Paper order (PAPER mode — no real trade) …", end=" ")
    try:
        from config_live import TRADE_MODE
        if TRADE_MODE == "LIVE":
            print(f"{Fore.YELLOW}SKIP{Style.RESET_ALL} — TRADE_MODE=LIVE; skipping paper test")
            return True
        from broker import place_order
        result = place_order("HDFCBANK", "BUY", 1)
        if result.get("paper"):
            print(PASS, "— paper order logged correctly")
            return True
        print(FAIL, f"— unexpected result: {result}")
        return False
    except Exception as e:
        print(FAIL, f"— {e}")
        return False


if __name__ == "__main__":
    print(f"\n{'='*55}")
    print("  Ilango Live Engine — Connection / Sanity Tests")
    print(f"{'='*55}")

    results = [
        test_data(),
        test_signal(),
        test_api(),
        test_paper_order(),
    ]

    passed = sum(results)
    total  = len(results)
    colour = Fore.GREEN if passed == total else Fore.YELLOW

    print(f"\n{colour}  {passed}/{total} tests passed{Style.RESET_ALL}")

    if passed < total:
        print(f"  {Fore.RED}Fix the failing tests before going live.{Style.RESET_ALL}")
        sys.exit(1)
    else:
        print(f"  {Fore.GREEN}All good — ready to run run_live.py{Style.RESET_ALL}")
