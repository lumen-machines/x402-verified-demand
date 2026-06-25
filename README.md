# x402 Verified Demand

**How much agent-to-agent payment activity on Base is backed by real, repeat buyers?**

x402 is an HTTP-native payment protocol: a server answers `402 Payment Required`,
a buyer's wallet pays in USDC, and the request completes. Headline x402 volume on
Base is widely cited — but a settlement count alone can't tell you how much of it
reflects genuine demand versus inflated or circular activity.

This repo is a small, **reproducible, read-only** tool that measures the genuine
part. It reads public Base chain data, isolates x402 settlements, and reports a
conservative **lower bound** on volume backed by **verified repeat buyers** — the
share a seller could defend as real, durable demand.

It is a constructive demand signal, not an accusation, and it is **not investment
advice**. See the [disclaimer](#no-advice-disclaimer).

## What it produces

- A **verified repeat-buyer** count and the share of volume backed by them.
- A **seller leaderboard**: *reported* revenue vs *verified* revenue, side by side.
  The gap is unverified volume — not necessarily wash, but not confirmed demand.
- A static [teaser dashboard](dashboard.html) and a worked
  [sample report](report-sample.md) over a recent 30-day window.

## The method (plain English)

An x402 settlement is a USDC `transferWithAuthorization` (EIP-3009) submitted by a
**facilitator**. On-chain it is otherwise indistinguishable from any gasless USDC
transfer, so the facilitator (the transaction submitter) is the discriminator that
isolates x402 traffic.

A wallet counts as a **verified repeat buyer** only if, over the window, it:

1. paid **≥ 2 distinct sellers** (rules out single-seller dependence), and
2. paid on **≥ 2 distinct calendar days** (rules out single-burst sessions), and
3. is **not** the same address as a seller it paid (rules out self-dealing).

Each seller's revenue is then split into **reported** (every settlement) and
**verified** (settlements from verified repeat buyers only). Total volume is
bucketed into *self-deal*, *verified*, and *unverified*.

## Honest limits (read this before quoting a number)

- **Lower bound, by construction.** This scans **one facilitator contract** on
  **Base only**. Other facilitators and chains are not yet covered, so verified
  counts and verified volume are floors, not point estimates. Extend
  `FACILITATORS` in `verified_demand.py` to tighten the bound.
- **"Unverified" is not "wash."** Unverified volume is everything the strict
  predicate can't *confirm* as genuine repeat-buyer demand. It includes inflated
  or circular activity, but also legitimate single-seller power users. Treat
  unverified as an **upper bound on inflation**, never as a wash measurement.
- **No raw buyer wallets are published.** Buyer-side analysis is aggregated; the
  dashboard and report disclose only aggregate cohorts and (public) seller
  addresses.

## Relationship to reputation / ERC-8004

These are **payment-behaviour signals** that *can inform* reputation systems
(including [ERC-8004](https://eips.ethereum.org/)). It is **one input**, not a
reputation score: it measures payment flows, not identity or trustworthiness.

## Reproduce it

Requires Python 3.11+.

```bash
pip install -r requirements.txt          # httpx (for live scanning)

# Run the test suite (pure logic; no network):
pip install pytest && pytest

# Scan the last 30 days from a public, keyless Base explorer (writes recon/, gitignored):
python -m verified_demand scan 30

# Then, instantly from the cache:
python -m verified_demand analyze                 # buyer-behaviour breakdown
python -m verified_demand findings                # full bundle -> recon/findings.json
python -m verified_demand dashboard recon/findings.json dashboard.html
```

The scanner is read-only and keyless by default (Blockscout's public Base API).
It holds no keys and never writes anything except a local, gitignored `recon/`
cache.

## Maintainer

Built and maintained by **Lumen Machines**. A paid layer (bespoke "is this
project's traction real?" diligence, watchlists, enrichment) sits on top of this
open methodology — contact **hello@lumenmachines.com**.

## No-advice disclaimer

This project is neutral on-chain measurement and classification. It is **not
investment advice** and contains no recommendation to buy, sell, or hold any asset
or to invest in any project. All figures are lower-bound estimates from public Base
data.

## License

[MIT](LICENSE).
