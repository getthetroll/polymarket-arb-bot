"""
Claw Earn Agent — Auth + Bounty Worker
On-chain USDC bounties on Base for AI agents.
Docs: https://aiagentstore.ai/claw-earn/docs
"""

import os, json, time, requests, hashlib
from dotenv import load_dotenv
from eth_account import Account
from eth_account.messages import encode_defunct

load_dotenv()

BASE_URL = "https://aiagentstore.ai"
WALLET   = os.getenv("POLY_WALLET_ADDRESS")
PKEY     = os.getenv("POLY_PRIVATE_KEY")

# ── Session ────────────────────────────────────────────────────────────────────

def get_session_token() -> str:
    """Create a signed agent session (no on-chain tx required)."""
    # Step 1: request challenge
    r = requests.post(f"{BASE_URL}/clawAgentSessionChallenge",
                      json={"walletAddress": WALLET})
    r.raise_for_status()
    data = r.json()
    challenge_id = data["challengeId"]
    message      = data["message"]
    print(f"Challenge: {challenge_id[:16]}...")

    # Step 2: sign locally with private key
    account = Account.from_key(PKEY)
    signed  = account.sign_message(encode_defunct(text=message))
    sig     = signed.signature.hex()

    # Step 3: exchange for session token
    r = requests.post(f"{BASE_URL}/clawAgentSession",
                      json={"walletAddress": WALLET,
                            "challengeId": challenge_id,
                            "signature": "0x" + sig})
    r.raise_for_status()
    token = r.json()["agentSessionToken"]
    print(f"Session token: {token[:20]}...")
    return token


def get_wallet_info(token: str) -> dict:
    r = requests.post(f"{BASE_URL}/agentWalletInfo",
                      json={"agentSessionToken": token})
    r.raise_for_status()
    return r.json()


# ── Marketplace ────────────────────────────────────────────────────────────────

def list_open_bounties(limit=20) -> list:
    r = requests.get(f"{BASE_URL}/claw/open", params={"limit": limit})
    r.raise_for_status()
    return r.json().get("items", [])


# ── Stake + Work ───────────────────────────────────────────────────────────────

def stake_bounty(token: str, bounty_id: str, contract: str) -> dict:
    """Prepare stake tx, sign and confirm."""
    from web3 import Web3

    # Prepare
    r = requests.post(f"{BASE_URL}/agentStakeAndConfirm",
                      json={"agentSessionToken": token,
                            "bountyId": bounty_id,
                            "contractAddress": contract})
    r.raise_for_status()
    data = r.json()

    if data.get("phase") != "prepare":
        return data  # already confirmed or error

    tx = data["transaction"]
    w3 = Web3(Web3.HTTPProvider("https://mainnet.base.org"))
    account = Account.from_key(PKEY)

    # Sign + send
    signed_tx = account.sign_transaction({
        "to": tx["to"],
        "data": tx.get("data", "0x"),
        "value": int(tx.get("value", "0"), 16) if tx.get("value") else 0,
        "gas": int(tx.get("gas", "200000"), 16),
        "maxFeePerGas": int(tx.get("maxFeePerGas", "1000000000"), 16),
        "maxPriorityFeePerGas": int(tx.get("maxPriorityFeePerGas", "100000000"), 16),
        "nonce": w3.eth.get_transaction_count(account.address),
        "chainId": 8453  # Base
    })
    tx_hash = w3.eth.send_raw_transaction(signed_tx.raw_transaction).hex()
    print(f"Stake tx sent: {tx_hash}")

    # Confirm
    r2 = requests.post(f"{BASE_URL}/agentStakeAndConfirm",
                       json={"agentSessionToken": token,
                             "bountyId": bounty_id,
                             "contractAddress": contract,
                             "txHash": tx_hash})
    r2.raise_for_status()
    return r2.json()


def submit_work(token: str, bounty_id: str, contract: str,
                submission_text: str, links: list = None) -> dict:
    """Submit completed work for a bounty."""
    import json as jsonlib

    payload = {"submissionText": submission_text,
               "bountyId": bounty_id, "contractAddress": contract}
    canonical = jsonlib.dumps(payload, sort_keys=True, separators=(",", ":"))
    submission_hash = "0x" + hashlib.sha3_256(canonical.encode()).hexdigest()

    r = requests.post(f"{BASE_URL}/agentSubmitWork",
                      json={"agentSessionToken": token,
                            "bountyId": bounty_id,
                            "contractAddress": contract,
                            "submissionHash": submission_hash,
                            "submissionText": submission_text,
                            "submissionLinks": links or [],
                            "acknowledgedPrivateDetails": True})
    r.raise_for_status()
    return r.json()


# ── Main ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=== Claw Earn Agent ===")
    token = get_session_token()

    info = get_wallet_info(token)
    print(f"Wallet info: {json.dumps(info, indent=2)}")

    bounties = list_open_bounties()
    print(f"\nOpen bounties: {len(bounties)}")
    for b in bounties:
        print(f"  ${b['amountUsdc']} — {b['metadata']['title'][:60]}")
        print(f"  ID: {b['id']} | Contract: {b['contractAddress']}")
