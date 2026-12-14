#!/usr/bin/env python3
"""Deploy ClaimRegistry to GenLayer Studio (studionet) and exercise it.

Submits two claims (one true, one false) against public sources and
verifies both on-chain. Test GEN only. Never prints private keys.

Usage: ~/workspace/genlayer-portal/.venv/bin/python scripts/deploy_and_test.py
Writes deployment.json in the project root.
"""
import json
import os
import time

from eth_account import Account
from eth_utils import to_checksum_address
from genlayer_py import create_client
from genlayer_py.chains import studionet

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WALLET_FILE = os.path.expanduser(
    os.environ.get(
        "CLAIMCHECK_KEY_FILE", "~/workspace/genlayer-portal/agent-wallet.json"
    )
)
CONTRACT_FILE = os.path.join(ROOT, "contracts", "claim_registry.py")
OUT_FILE = os.path.join(ROOT, "deployment.json")
EXPLORER = "https://explorer-studio.genlayer.com/tx/"


def log(event, **fields):
    print(json.dumps({"event": event, **fields}), flush=True)


def tx_hash(tx) -> str:
    h = tx.hex() if hasattr(tx, "hex") else str(tx)
    return h if h.startswith("0x") else "0x" + h


def fees_for_write(client, account, address, method, args, value=0):
    estimate = client.estimate_transaction_fees_for_write(
        address=to_checksum_address(address),
        function_name=method,
        account=account,
        args=args,
        value=value,
    )
    fees = {"distribution": estimate["distribution"], "feeValue": estimate["feeValue"]}
    if estimate.get("messageAllocations"):
        fees["messageAllocations"] = estimate["messageAllocations"]
    return fees


def wait_decided(client, h, label):
    deadline = time.time() + 1200
    last = None
    while time.time() < deadline:
        tx = client.get_transaction(h)
        lifecycle = tx.get("lifecycle", {}) if isinstance(tx, dict) else {}
        status = f"{lifecycle.get('state')}/{lifecycle.get('outcome')}"
        if status != last:
            last = status
            log("tx_status", label=label, tx=h, status=last)
        if lifecycle.get("state") in ("decided", "finalized") and lifecycle.get(
            "outcome"
        ) in ("accepted", "majority_agree", None):
            return tx
        if lifecycle.get("outcome") in ("undetermined", "failed", "canceled", "cancelled"):
            raise RuntimeError(f"{label} tx {h} ended {last}")
        time.sleep(10)
    raise TimeoutError(f"{label} tx {h} not decided, last={last}")


def write(client, account, address, method, args, label):
    fees = fees_for_write(client, account, address, method, args)
    h = tx_hash(
        client.write_contract(
            address=address, function_name=method, account=account, args=args, fees=fees
        )
    )
    log(label + "_sent", tx=h, explorer=EXPLORER + h)
    wait_decided(client, h, label)
    return h


CLAIMS = [
    (
        "Python was first released in 1991.",
        "https://en.wikipedia.org/wiki/Python_(programming_language)",
    ),
    (
        "example.org is a commercial shopping website.",
        "https://example.org",
    ),
]


def main():
    with open(WALLET_FILE) as f:
        account = Account.from_key(json.load(f)["private_key"])
    client = create_client(chain=studionet, account=account)
    log("account", address=account.address)
    if client.get_balance(account.address) < 5 * 10**17:
        h = tx_hash(client.fund_account(account.address, 10**18))
        log("funded", tx=h)
        time.sleep(5)

    with open(CONTRACT_FILE) as f:
        code = f.read()

    existing = os.environ.get("CLAIM_REGISTRY_ADDRESS")
    existing_tx = os.environ.get("CLAIM_REGISTRY_DEPLOY_TX")
    if existing and existing_tx:
        address, deploy_tx = to_checksum_address(existing), existing_tx
        log("reusing_deployment", address=address, tx=deploy_tx)
    else:
        estimate = client.estimate_transaction_fees()
        fees = None
        if isinstance(estimate, dict) and "distribution" in estimate:
            fees = {
                "distribution": estimate["distribution"],
                "feeValue": estimate["feeValue"],
            }
            if estimate.get("messageAllocations"):
                fees["messageAllocations"] = estimate["messageAllocations"]
        deploy_tx = tx_hash(client.deploy_contract(code=code, account=account, fees=fees))
        log("deploy_sent", tx=deploy_tx, explorer=EXPLORER + deploy_tx)
        receipt = wait_decided(client, deploy_tx, "deploy")
        address = None
        if isinstance(receipt, dict):
            for key in ("contract_address", "recipient", "to_address", "address"):
                if receipt.get(key):
                    address = to_checksum_address(str(receipt[key]))
                    break
        if not address:
            raise RuntimeError("could not determine deployed contract address")
    log("deployed", address=address)

    record = {
        "network": "GenLayer Studio (studionet, chain 61999)",
        "contract_address": address,
        "deploy_tx": deploy_tx,
        "deploy_explorer": EXPLORER + deploy_tx,
        "deployer": account.address,
        "transactions": {},
        "claims": [],
    }

    for i, (claim, source) in enumerate(CLAIMS, start=1):
        h = write(client, account, address, "submit_claim", [claim, source], f"submit_{i}")
        record["transactions"][f"submit_claim_{i}"] = h
        count = int(client.read_contract(address=address, function_name="get_claim_count", args=[]))
        claim_id = count
        h = write(client, account, address, "verify_claim", [claim_id], f"verify_{i}")
        record["transactions"][f"verify_claim_{i}"] = h
        state = client.read_contract(address=address, function_name="get_claim", args=[claim_id])
        parsed = json.loads(state) if isinstance(state, str) else state
        log("claim_result", claim=parsed)
        record["claims"].append(parsed)

    record["explorer_links"] = {k: EXPLORER + v for k, v in record["transactions"].items()}
    with open(OUT_FILE, "w") as f:
        json.dump(record, f, indent=2)
    log("done", out=OUT_FILE, address=address)


if __name__ == "__main__":
    main()
