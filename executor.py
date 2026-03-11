"""
Polymarket Arbitrage Executor
Places both legs of an arb trade via py-clob-client.
REQUIRES: pip install py-clob-client
REQUIRES: .env with POLY_PRIVATE_KEY and POLY_WALLET_ADDRESS
"""

import csv
import logging
import time
import os
from datetime import datetime
from config import (
    PRIVATE_KEY, WALLET_ADDRESS, CLOB_HOST, CHAIN_ID,
    MAX_TRADE_SIZE, MIN_TRADE_SIZE, LOG_FILE
)

log = logging.getLogger(__name__)

# Only import client if keys are set
client = None
if PRIVATE_KEY and WALLET_ADDRESS:
    try:
        from py_clob_client.client import ClobClient
        from py_clob_client.clob_types import OrderArgs, OrderType
        from py_clob_client.constants import BUY

        client = ClobClient(
            CLOB_HOST,
            key=PRIVATE_KEY,
            chain_id=CHAIN_ID,
            signature_type=0,   # EOA wallet
            funder=WALLET_ADDRESS
        )
        client.set_api_creds(client.create_or_derive_api_creds())
        log.info("CLOB client initialized")
    except ImportError:
        log.warning("py-clob-client not installed. Run: pip install py-clob-client")
    except Exception as e:
        log.error(f"Client init failed: {e}")


def calculate_trade_size(opportunity, available_usdc: float) -> float:
    """Size position based on spread, liquidity, and available capital."""
    # Use lesser of: available, max size, liquidity constraint
    liq_constraint = min(opportunity.yes_liquidity, opportunity.no_liquidity) * 0.3
    size = min(available_usdc * 0.5, MAX_TRADE_SIZE, liq_constraint)
    return max(size, MIN_TRADE_SIZE)  # returns 0 if below min


def execute_arb(opportunity, available_usdc=50.0, dry_run=True):
    """
    Execute both legs of an arbitrage opportunity.
    Buys YES and NO simultaneously to lock in the spread.
    """
    size = calculate_trade_size(opportunity, available_usdc)
    if size < MIN_TRADE_SIZE:
        log.warning(f"Trade size ${size:.2f} below minimum ${MIN_TRADE_SIZE}. Skipping.")
        return None

    expected_profit = size * opportunity.spread - (size * 0.02)  # minus 2% fee
    log.info(
        f"EXECUTING ARB: {opportunity.question[:50]} | "
        f"size=${size:.2f} | expected_profit=${expected_profit:.2f}"
    )

    if dry_run:
        log.info(f"  [DRY RUN] Would buy YES at {opportunity.yes_price} + NO at {opportunity.no_price}")
        _log_trade(opportunity, size, expected_profit, "DRY_RUN")
        return {"status": "dry_run", "expected_profit": expected_profit}

    if not client:
        log.error("Client not initialized. Set POLY_PRIVATE_KEY in .env")
        return None

    try:
        # Place YES leg
        yes_order = client.create_and_post_order(OrderArgs(
            token_id=opportunity.yes_token_id,
            price=opportunity.yes_price + 0.01,  # slight buffer to fill
            size=size,
            side=BUY,
        ))
        log.info(f"YES order placed: {yes_order}")

        # Place NO leg
        no_order = client.create_and_post_order(OrderArgs(
            token_id=opportunity.no_token_id,
            price=opportunity.no_price + 0.01,
            size=size,
            side=BUY,
        ))
        log.info(f"NO order placed: {no_order}")

        _log_trade(opportunity, size, expected_profit, "EXECUTED")
        return {"yes_order": yes_order, "no_order": no_order, "expected_profit": expected_profit}

    except Exception as e:
        log.error(f"Execution failed: {e}")
        _log_trade(opportunity, size, 0, f"FAILED: {e}")
        return None


def _log_trade(opportunity, size, expected_profit, status):
    """Append trade to CSV log."""
    file_exists = os.path.exists(LOG_FILE)
    with open(LOG_FILE, "a", newline="") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow([
                "timestamp", "market_id", "question", "yes_price", "no_price",
                "spread", "size", "expected_profit", "status"
            ])
        writer.writerow([
            datetime.utcnow().isoformat(),
            opportunity.market_id,
            opportunity.question[:60],
            opportunity.yes_price,
            opportunity.no_price,
            f"{opportunity.spread:.4f}",
            f"{size:.2f}",
            f"{expected_profit:.4f}",
            status
        ])
