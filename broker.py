# =============================================================================
# broker.py — Stocksdeveloper webhook API wrapper
# =============================================================================
# Matches the exact payload format used by all other bots in this project:
#   POST https://tv.stocksdeveloper.in/
#   Params: apiKey, account
#   Body:   {"command": "PLACE_ORDERS", "orders": [...]}
#   productType: "INTRADAY" = Zerodha MIS
# =============================================================================

import requests
from config_live import SDAPI_URL, SDAPI_KEY, SDAPI_ACCOUNT, TRADE_MODE


def _post(payload: dict) -> dict:
    """Send a command to the Stocksdeveloper webhook endpoint."""
    params = {
        "apiKey" : SDAPI_KEY,
        "account": SDAPI_ACCOUNT,
        "group"  : "false",
    }
    try:
        resp = requests.post(SDAPI_URL, params=params, json=payload, timeout=10)
        resp.raise_for_status()
        return resp.json() if resp.text else {"status": "ok"}
    except requests.exceptions.Timeout:
        return {"error": "Request timed out"}
    except requests.exceptions.HTTPError as e:
        return {"error": f"HTTP {e.response.status_code}: {e.response.text[:200]}"}
    except Exception as e:
        return {"error": str(e)}


def place_order(
    symbol    : str,
    trade_type: str,            # "BUY" or "SELL"
    qty       : int,
    order_type: str  = "MARKET",
    price     : float = 0.0,
) -> dict:
    """
    Place a single intraday (MIS) equity order on NSE.

    Parameters
    ----------
    symbol     : NSE ticker without suffix (e.g. "HDFCBANK")
    trade_type : "BUY" or "SELL"
    qty        : number of shares
    order_type : "MARKET" (default) | "LIMIT" | "SL-M"
    price      : limit price (for LIMIT) or trigger price (for SL-M)

    In PAPER mode the order is logged but NOT sent to the broker.
    """
    order: dict = {
        "variety"    : "REGULAR",
        "exchange"   : "NSE",
        "symbol"     : symbol,
        "tradeType"  : trade_type,
        "orderType"  : order_type,
        "productType": "INTRADAY",
        "quantity"   : qty,
    }
    if order_type == "LIMIT" and price:
        order["price"] = round(price, 2)
    if order_type == "SL-M" and price:
        order["triggerPrice"] = round(price, 2)

    payload = {"command": "PLACE_ORDERS", "orders": [order]}

    if TRADE_MODE != "LIVE":
        # Paper mode — log and return without calling API
        print(f"    [PAPER ORDER] {trade_type} {qty}× {symbol} @ {order_type}"
              + (f" ₹{price:.2f}" if price else ""))
        return {"paper": True, "simulated": order}

    return _post(payload)


def square_off(symbol: str, qty: int, direction: str) -> dict:
    """
    Market-square-off an open intraday position.
    direction="LONG"  → place SELL MARKET
    direction="SHORT" → place BUY  MARKET
    """
    trade_type = "SELL" if direction == "LONG" else "BUY"
    return place_order(symbol, trade_type, qty, order_type="MARKET")
