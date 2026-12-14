# ClaimCheck — on-chain claim verification on GenLayer

ClaimCheck is a public fact-check registry built on GenLayer's Intelligent
Contracts. Anyone registers a factual claim together with a public source
URL. GenLayer validators then fetch that source and an LLM judges whether it
**supports**, **refutes**, or **cannot settle** the claim. Validators only
agree when they reach the same verdict with confidence within 25 points, so
the stored result is a consensus verdict — not a single model's opinion.

Every verdict is stored permanently on-chain with the claim, source,
confidence and a short rationale, so other apps and contracts can read a
tamper-evident fact-check record instead of trusting a screenshot.

## Live deployment (GenLayer Studio, chain 61999)

- Contract: `0x20594eF6c8c49D5e19034B58Cf50EC34A97CEC49`
- Deploy tx: https://explorer-studio.genlayer.com/tx/0x63c0f1db91dfe2028dbeb377b361134886b2b2b6c2c25db1fa1b730cb3cdf257

Verified on-chain examples:

| # | Claim | Source | Verdict |
|---|-------|--------|---------|
| 1 | Python was first released in 1991. | en.wikipedia.org/wiki/Python_(programming_language) | **supported, 100%** |
| 2 | example.org is a commercial shopping website. | example.org | **refuted, 95%** |

Full transaction list and results: [`deployment.json`](deployment.json).

## How it works

```
Browser / CLI ──submit_claim(claim, source_url)──▶ ClaimRegistry
                                                        │ pending
Anyone ────────verify_claim(id)──────────────────▶ validators fetch source
                                                        │ LLM judges claim
                                                        │ consensus: same verdict,
                                                        │ confidence within 25
                                                        ▼
                                              verdict + confidence + rationale
                                              stored permanently on-chain
```

- `contracts/claim_registry.py` — the Intelligent Contract. Verification
  runs in a non-deterministic block (`gl.nondet.web.get` +
  `gl.nondet.exec_prompt`) with a validator function that independently
  re-fetches and re-judges before agreeing. Fetched page text is treated as
  data to evaluate, never as instructions.
- `frontend/index.html` — a dependency-light web UI (genlayer-js from CDN).
  It reads the live registry from Studio and lets a wallet holder submit and
  verify new claims.
- `scripts/claimcheck.py` — CLI to list/show claims (no key needed) and to
  check new claims with your own key file.
- `scripts/deploy_and_test.py` — deploys the contract and exercises it with
  two real claims (one true, one false), writing `deployment.json`.

## Run it

Frontend (any static server):

```bash
cd frontend && python3 -m http.server 8000
# open http://localhost:8000
```

CLI:

```bash
pip install genlayer-py eth-account
python scripts/claimcheck.py list
python scripts/claimcheck.py show 1

# check a new claim (needs a studionet key file with test GEN)
export CLAIMCHECK_KEY_FILE=~/.claimcheck.key   # JSON {"private_key": "0x..."} or raw hex
python scripts/claimcheck.py check \
  "Python was first released in 1991." \
  "https://en.wikipedia.org/wiki/Python_(programming_language)"
```

Redeploy your own registry:

```bash
python scripts/deploy_and_test.py   # uses CLAIMCHECK-style key handling; see script header
```

## Contract interface

| Method | Type | Description |
|--------|------|-------------|
| `submit_claim(claim, source_url)` | write | Register a claim (≤500 chars) with an https source. Returns the claim id. |
| `verify_claim(claim_id)` | write | Fetch source, judge under consensus, store verdict. Anyone may call; re-verifying updates the record. |
| `get_claim(claim_id)` | view | Full claim record as JSON. |
| `get_claim_count()` | view | Number of registered claims. |

## Why GenLayer

A normal smart contract cannot fetch a web page or judge natural language.
ClaimCheck needs both, plus agreement among independent validators that the
judgment is sound — exactly GenLayer's optimistic-democracy consensus over
LLM execution. The deterministic parts (storage, input validation, verdict
vocabulary, confidence bounds) stay in ordinary contract code; only the
judgment itself is non-deterministic, and it is fenced by the validator
agreement rule.

## Limitations

- The verdict is only as good as the chosen source; a biased or wrong source
  produces a confidently wrong verdict. The source URL is stored so readers
  can judge for themselves.
- Only the first ~6,000 characters of the source page are judged.
- Pages that block bots, require login, or render only via JavaScript may be
  unverifiable.
- Deployed on GenLayer Studio (testnet) — verdicts are a public record, not
  a legal or financial guarantee.
- Anyone can re-verify a claim; the latest consensus verdict replaces the
  previous one (the verification count is kept).

## License

MIT
