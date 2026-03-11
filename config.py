# Polymarket Arb Bot — Config
# Copy .env.example to .env and fill in your values

import os
from dotenv import load_dotenv
load_dotenv()

# Wallet (Polygon)
PRIVATE_KEY = os.getenv("POLY_PRIVATE_KEY", "")
WALLET_ADDRESS = os.getenv("POLY_WALLET_ADDRESS", "0xf5bAD39aeB2f6E02322878C1C82783fE740b397c")

# Polymarket CLOB
CLOB_HOST = "https://clob.polymarket.com"
CHAIN_ID = 137  # Polygon

# Strategy thresholds
MIN_SPREAD = 0.03        # Minimum Yes+No discount to trigger (3% = covers fees + profit)
MIN_LIQUIDITY = 50.0     # Min $ available on each side before entering
MAX_TRADE_SIZE = 15.0    # Max $ per trade leg (conservative on $30 balance)
MIN_TRADE_SIZE = 5.0     # Min $ per trade leg

# Risk controls
MAX_OPEN_POSITIONS = 5   # Don't stack too many simultaneous arbs
DAILY_LOSS_LIMIT = 10.0  # Stop trading if daily loss exceeds this

# Logging
LOG_FILE = "trades.csv"
