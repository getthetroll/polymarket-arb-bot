"""
Polymarket Arbitrage Scanner
Polls all active binary markets and flags Yes+No < $1 opportunities.
"""

import asyncio
import json
import time
import logging
from dataclasses import dataclass
from typing import Optional
import requests
from config import MIN_SPREAD, MIN_LIQUIDITY

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API  = "https://clob.polymarket.com"


@dataclass
class ArbOpportunity:
    market_id: str
    question: str
    yes_token_id: str
    no_token_id: str
    yes_price: float
    no_price: float
    spread: float          # 1.0 - (yes+no) = discount
    yes_liquidity: float
    no_liquidity: float
    detected_at: float


def get_active_markets(limit=500) -> list:
    """Fetch active binary markets from Gamma API."""
    try:
        r = requests.get(
            f"{GAMMA_API}/markets",
            params={"active": "true", "closed": "false", "limit": limit},
            timeout=10
        )
        r.raise_for_status()
        return r.json()
    except Exception as e:
        log.error(f"Failed to fetch markets: {e}")
        return []


def get_order_book_depth(token_id: str, side: str = "buy") -> float:
    """Get available liquidity for a token on the CLOB."""
    try:
        r = requests.get(
            f"{CLOB_API}/book",
            params={"token_id": token_id},
            timeout=5
        )
        r.raise_for_status()
        book = r.json()
        orders = book.get("asks" if side == "buy" else "bids", [])
        # Sum available liquidity at best prices
        total = sum(float(o.get("size", 0)) * float(o.get("price", 0)) for o in orders[:5])
        return total
    except Exception as e:
        log.warning(f"Order book fetch failed for {token_id}: {e}")
        return 0.0


def scan_for_arb(markets: list) -> list[ArbOpportunity]:
    """Find binary markets where Yes + No < 1.0 - MIN_SPREAD."""
    opportunities = []

    for market in markets:
        tokens = market.get("tokens", [])
        if len(tokens) != 2:
            continue

        yes = next((t for t in tokens if t.get("outcome", "").lower() == "yes"), None)
        no  = next((t for t in tokens if t.get("outcome", "").lower() == "no"), None)
        if not yes or not no:
            continue

        yes_price = float(yes.get("price", 1.0))
        no_price  = float(no.get("price", 1.0))
        combined  = yes_price + no_price
        spread    = 1.0 - combined

        if spread < MIN_SPREAD:
            continue

        # Check liquidity
        yes_liq = get_order_book_depth(yes.get("token_id", ""))
        no_liq  = get_order_book_depth(no.get("token_id", ""))

        if yes_liq < MIN_LIQUIDITY or no_liq < MIN_LIQUIDITY:
            log.debug(f"Skipping {market.get('question', '')[:40]} - insufficient liquidity")
            continue

        opp = ArbOpportunity(
            market_id    = market.get("id", ""),
            question     = market.get("question", "")[:80],
            yes_token_id = yes.get("token_id", ""),
            no_token_id  = no.get("token_id", ""),
            yes_price    = yes_price,
            no_price     = no_price,
            spread       = spread,
            yes_liquidity = yes_liq,
            no_liquidity  = no_liq,
            detected_at  = time.time()
        )
        opportunities.append(opp)
        log.info(f"ARB FOUND: {opp.question} | spread={spread:.2%} | yes={yes_price} no={no_price}")

    return sorted(opportunities, key=lambda x: x.spread, reverse=True)


def run_scanner(interval_seconds=30, dry_run=True):
    """Main scan loop. dry_run=True just logs, doesn't trade."""
    log.info(f"Scanner started — interval={interval_seconds}s dry_run={dry_run}")
    while True:
        try:
            markets = get_active_markets()
            log.info(f"Fetched {len(markets)} active markets")
            opps = scan_for_arb(markets)

            if opps:
                log.info(f"=== {len(opps)} OPPORTUNITIES FOUND ===")
                for o in opps[:5]:
                    log.info(
                        f"  {o.question} | spread={o.spread:.2%} "
                        f"| liq_yes=${o.yes_liquidity:.0f} liq_no=${o.no_liquidity:.0f}"
                    )
                if not dry_run:
                    # executor.execute_arb(opps[0])  # uncomment when executor ready
                    pass
            else:
                log.info("No opportunities this scan.")

        except Exception as e:
            log.error(f"Scanner error: {e}")

        time.sleep(interval_seconds)


if __name__ == "__main__":
    run_scanner(interval_seconds=30, dry_run=True)
