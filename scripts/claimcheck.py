#!/usr/bin/env python3
"""ClaimCheck CLI — read and write the ClaimRegistry on GenLayer Studio.

Examples:
  python scripts/claimcheck.py list
  python scripts/claimcheck.py show 1
  CLAIMCHECK_KEY_FILE=~/.claimcheck.key python scripts/claimcheck.py check \
      "Python was first released in 1991." \
      "https://en.wikipedia.org/wiki/Python_(programming_language)"

Reads need no key. Writes use the key file named by CLAIMCHECK_KEY_FILE
(a JSON file with a "private_key" field, or a raw hex key). The key is
never printed. Test GEN only (studionet faucet).
"""
import json
import os
import sys
import time

from eth_account import Account
from eth_utils import to_checksum_address
from genlayer_py import create_client
from genlayer_py.chains import studionet

CONTRACT = os.environ.get(
    "CLAIM_REGISTRY_ADDRESS", "0x20594eF6c8c49D5e19034B58Cf50EC34A97CEC49"
)
EXPLORER = "https://explorer-studio.genlayer.com/tx/"


def load_account():
    path = os.environ.get("CLAIMCHECK_KEY_FILE")
    if not path:
        raise SystemExit("set CLAIMCHECK_KEY_FILE to a key file for writes")
    with open(os.path.expanduser(path)) as f:
        content = f.read().strip()
    key = json.loads(content)["private_key"] if content.startswith("{") else content
    return Account.from_key(key)


def tx_hash(tx) -> str:
    h = tx.hex() if hasattr(tx, "hex") else str(tx)
    return h if h.startswith("0x") else "0x" + h


def wait_decided(client, h):
    deadline = time.time() + 1200
    while time.time() < deadline:
        tx = client.get_transaction(h)
        lifecycle = tx.get("lifecycle", {}) if isinstance(tx, dict) else {}
        if lifecycle.get("state") in ("decided", "finalized") and lifecycle.get(
            "outcome"
        ) in ("accepted", "majority_agree", None):
            return
        if lifecycle.get("outcome") in ("undetermined", "failed", "cancelled"):
            raise SystemExit(f"tx {h} ended {lifecycle}")
        time.sleep(8)
    raise SystemExit(f"tx {h} not decided in time")


def write(client, account, method, args):
    estimate = client.estimate_transaction_fees_for_write(
        address=to_checksum_address(CONTRACT),
        function_name=method,
        account=account,
        args=args,
        value=0,
    )
    fees = {"distribution": estimate["distribution"], "feeValue": estimate["feeValue"]}
    if estimate.get("messageAllocations"):
        fees["messageAllocations"] = estimate["messageAllocations"]
    h = tx_hash(
        client.write_contract(
            address=CONTRACT, function_name=method, account=account, args=args, fees=fees
        )
    )
    print(f"{method}: {EXPLORER}{h}")
    wait_decided(client, h)
    return h


def read_claim(client, claim_id):
    raw = client.read_contract(
        address=CONTRACT, function_name="get_claim", args=[claim_id]
    )
    return json.loads(raw) if isinstance(raw, str) else raw


def main(argv):
    # genlayer-py reads still need an account object; an ephemeral one is
    # enough for view calls and never signs anything.
    client = create_client(chain=studionet, account=Account.create())
    if not argv or argv[0] == "list":
        count = int(
            client.read_contract(
                address=CONTRACT, function_name="get_claim_count", args=[]
            )
        )
        for claim_id in range(1, count + 1):
            c = read_claim(client, claim_id)
            print(
                f"#{c['id']} [{c['verdict'] or c['status']}"
                f"{' ' + str(c['confidence']) + '%' if c['status'] == 'verified' else ''}]"
                f" {c['claim']}"
            )
            if c["rationale"]:
                print(f"    {c['rationale']}")
        return
    if argv[0] == "show" and len(argv) == 2:
        print(json.dumps(read_claim(client, int(argv[1])), indent=2))
        return
    if argv[0] == "check" and len(argv) == 3:
        account = load_account()
        client = create_client(chain=studionet, account=account)
        if client.get_balance(account.address) < 5 * 10**17:
            client.fund_account(account.address, 10**18)
            time.sleep(5)
        write(client, account, "submit_claim", [argv[1], argv[2]])
        claim_id = int(
            client.read_contract(
                address=CONTRACT, function_name="get_claim_count", args=[]
            )
        )
        write(client, account, "verify_claim", [claim_id])
        print(json.dumps(read_claim(client, claim_id), indent=2))
        return
    raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
