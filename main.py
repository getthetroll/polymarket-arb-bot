"""
Polymarket Arb Bot — Main Loop
Scans markets, detects Yes+No < $1 opportunities, executes both legs live.
"""

import time
import logging
import csv
import os
from datetime import datetime
from dotenv import load_dotenv
load_dotenv()

from py_clob_client.client import ClobClient
from py_clob_client.clob_types import OrderArgs
BUY = "BUY"

from scanner import get_active_markets, scan_for_arb, ArbOpportunity
from config import (
    PRIVATE_KEY, WALLET_ADDRESS, CLOB_HOST, CHAIN_ID,
    MIN_SPREAD, MAX_TRADE_SIZE, MIN_TRADE_SIZE, DAILY_LOSS_LIMIT, LOG_FILE
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler("arb_bot.log"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)

# --- Init CLOB client ---
client = ClobClient(
    CLOB_HOST,
    key=PRIVATE_KEY,
    chain_id=CHAIN_ID,
    signature_type=0,
    funder=WALLET_ADDRESS
)
client.set_api_creds(client.create_or_derive_api_creds())
log.info(f"Authenticated | wallet={WALLET_ADDRESS}")

# --- State ---
daily_pnl = 0.0
trades_today = 0
open_positions = {}  # market_id -> trade info


def log_trade(opp, size, expected_profit, status):
    exists = os.path.exists(LOG_FILE)
    with open(LOG_FILE, "a", newline="") as f:
        w = csv.writer(f)
        if not exists:
            w.writerow(["timestamp","market_id","question","yes_price","no_price",
                        "spread","size","expected_profit","status"])
        w.writerow([
            datetime.utcnow().isoformat(),
            opp.market_id, opp.question[:60],
            opp.yes_price, opp.no_price,
            f"{opp.spread:.4f}", f"{size:.2f}",
            f"{expected_profit:.4f}", status
        ])


def execute_arb(opp: ArbOpportunity) -> bool:
    global daily_pnl, trades_today

    if daily_pnl <= -DAILY_LOSS_LIMIT:
        log.warning(f"Daily loss limit hit (${daily_pnl:.2f}). Pausing.")
        return False

    size = min(MAX_TRADE_SIZE, opp.yes_liquidity * 0.2, opp.no_liquidity * 0.2)
    size = max(size, MIN_TRADE_SIZE)
    if size < MIN_TRADE_SIZE:
        return False

    # Net profit = spread * size - 2% fee on winning side
    expected_profit = (opp.spread * size) - (0.02 * size)
    if expected_profit <= 0:
        log.info(f"After-fee profit negative, skipping: {opp.question[:50]}")
        return False

    log.info(f"EXECUTING: {opp.question[:60]}")
    log.info(f"  YES={opp.yes_price} NO={opp.no_price} spread={opp.spread:.2%} size=${size:.2f} profit~${expected_profit:.3f}")

    try:
        yes_order = client.create_and_post_order(OrderArgs(
            token_id=opp.yes_token_id,
            price=round(opp.yes_price + 0.01, 4),
            size=round(size, 2),
            side=BUY,
        ))
        log.info(f"  YES order: {yes_order}")

        no_order = client.create_and_post_order(OrderArgs(
            token_id=opp.no_token_id,
            price=round(opp.no_price + 0.01, 4),
            size=round(size, 2),
            side=BUY,
        ))
        log.info(f"  NO order: {no_order}")

        trades_today += 1
        open_positions[opp.market_id] = {
            "yes_order": yes_order,
            "no_order": no_order,
            "expected_profit": expected_profit,
            "size": size,
            "time": datetime.utcnow().isoformat()
        }
        log_trade(opp, size, expected_profit, "EXECUTED")
        log.info(f"  Trade #{trades_today} logged. Expected profit: ${expected_profit:.3f}")
        return True

    except Exception as e:
        log.error(f"  Execution failed: {e}")
        log_trade(opp, size, 0, f"FAILED:{e}")
        return False


def run():
    log.info("=== Polymarket Arb Bot LIVE ===")
    log.info(f"Min spread: {MIN_SPREAD:.1%} | Max size: ${MAX_TRADE_SIZE} | Daily loss limit: ${DAILY_LOSS_LIMIT}")
    scan_interval = 30  # seconds

    while True:
        try:
            markets = get_active_markets(limit=300)
            opps = scan_for_arb(markets)

            if opps:
                log.info(f"Found {len(opps)} opportunities")
                for opp in opps[:3]:  # max 3 per scan cycle
                    if opp.market_id not in open_positions:
                        execute_arb(opp)
                        time.sleep(2)  # small delay between legs
            else:
                log.info(f"Scan complete — {len(markets)} markets, no arb found")

        except Exception as e:
            log.error(f"Loop error: {e}")

        time.sleep(scan_interval)


if __name__ == "__main__":
    run()
