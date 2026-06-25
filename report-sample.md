# x402 Verified Demand: June 2026

**Thesis:** Headline x402 volume on Base far exceeds the volume backed by verified repeat buyers; this report isolates and quantifies the genuine part.

*30-day observation window. Data: public Base chain via one facilitator contract. All figures are lower-bound estimates — see Methodology. This is a worked sample of the open methodology in this repo; reproduce it with `python -m verified_demand scan`.*

---

## 1. The Verification Finding

Over the 30-day window ending June 2026, the x402 facilitator contract recorded **$22,966.59 in total settled volume** across 772,130 settlements.

After applying the verification methodology, the volume breaks down as:

| Bucket | Volume (USD) | Share |
|---|---|---|
| Verified | $1,130.94 | **4.92%** |
| Unverified | $21,835.65 | 95.08% |
| Self-deal | $0.00 | 0.00% |

**Plain-English interpretation:**

- **Verified** — volume from wallets that bought from at least two distinct sellers on at least two distinct days, and that are not paying themselves. These are the buyers most likely to represent real agents or humans with genuine demand.
- **Unverified** — volume that cannot be *confirmed* as genuine under the strict predicate. It may include legitimate single-seller power users, and it may include inflated or circular activity. The share that is *at most* inflated is therefore **95.08%** of headline volume — an upper bound, not a measurement of wash.
- **Self-deal** — settlements where the buyer and seller are the same address (circular by construction). This bucket is 0.00% here because the volume that fails verification does so through other patterns, not direct self-dealing.

> **Coverage caveat:** These figures are a lower-bound estimate from a single facilitator contract on Base. The method confirms simple genuine-demand patterns and removes obvious self-dealing and single-wallet burst loops; sophisticated coordinated activity across many wallets is not separately detected. Verified volume of $1,130.94 is the floor; the genuine figure may be modestly higher.

---

## 2. Verified-Revenue Seller Leaderboard

The reported revenue number for each seller is their total settled volume. The verified figure counts only settlements from buyers that pass the genuine-repeat-buyer predicate. The gap between the two columns is the story — and a seller with strong verified retention can point to it as evidence of real demand.

| Rank | Seller Address | Reported (USD) | Verified (USD) | Retention | Verified Buyers | Verified Settlements |
|---|---|---|---|---|---|---|
| 1 | `0x325bdf6f7efab24a2210c48c1b64cab2eae1d430` | $304.32 | $140.15 | 46% | 158 | 4,917 |
| 2 | `0xe9030014f5dae217d0a152f02a043567b16c1abf` | $7,277.93 | $99.03 | 1.4% | 86 | 1,848 |
| 3 | `0x07f067959297767c887dbfa3c72379c66e82a045` | $98.88 | $88.40 | 89% | 51 | 299 |
| 4 | `0xca3cffdc216443a95fcde1d52a32645a34c7b5f0` | $40.00 | $40.00 | 100% | 2 | 2 |
| 5 | `0x2bb72231eed303cc91a462a1fa738b42b6a9ac6d` | $166.65 | $30.75 | 18% | 72 | 5,771 |
| 6 | `0x127462e296fac1a7f5cf33ba57bb2f0fff5cd0b6` | $27.34 | $27.25 | 99.6% | 19 | 95 |
| 7 | `0xcfa26f13c6c18307033ece13bbb8f470da5b4dbe` | $32.13 | $25.83 | 80% | 52 | 434 |
| 8 | `0x7fa8ac4b42fd0c97ca983bc73135edbea5bd6ab2` | $31.61 | $25.38 | 80% | 7 | 125 |
| 9 | `0xfbe7ff003a996d02cc62174dcc52edb21831b391` | $23.82 | $23.82 | 100% | 1 | 5 |
| 10 | `0x480cd46e6fade651a0437deadda53d5c8e7d846a` | $23.58 | $23.58 | 100% | 1 | 1 |

**Reading the table:** Seller #2 (`0xe903…`) has the largest reported figure ($7,277.93) but only **1.4%** of it is verified ($99.03) — most of its settlements come from wallets that don't pass the genuine predicate. By contrast, Seller #3 (`0x07f0…`) keeps **89%** of its reported volume after verification, and Seller #1 (`0x325b…`) leads on verified revenue at $140.15 with the broadest verified buyer base (158 distinct buyers). High retention is a constructive signal a seller can stand behind.

Seller addresses are public on-chain identifiers. No buyer wallet addresses are disclosed anywhere in this report.

---

## 3. Verified Buyer Cohorts

All buyer cohorts below are aggregated. No raw buyer wallet addresses are disclosed.

**Verified repeat buyers (strict predicate):** **453** wallets across the 30-day window. These wallets paid at least two distinct sellers on at least two distinct days and are not self-dealing.

**High-diversity buyers (5+ distinct sellers):** **124** of the 453 verified buyers paid five or more distinct sellers. These are the wallets with the broadest footprint — most consistent with agent-driven or power-user demand across the x402 ecosystem.

**High-spend buyers (≥$10 USD over 30 days):** Only **21** wallets crossed the $10/month threshold. This is a thin layer; the median verified buyer is a small spender with a modest, consistent pattern.

**Seller diversity reached by verified buyers:** Verified buyers collectively transacted with **412 distinct sellers** over the window. Demand is not concentrated on a handful of endpoints — the genuine economy, small as it is, spans much of the active seller set.

---

## 4. Signals in the Unverified Volume

The following patterns characterise the volume that does not pass verification. No buyer wallet addresses are named.

**Self-dealing loops:** A wallet acts as both buyer and seller in the same settlement — the buyer and seller addresses are identical on-chain. No external party paid. Address-level self-deals are excluded from verified volume. Cluster-level self-dealing — one operator using multiple distinct addresses they control — is NOT separately detected by this method; those settlements fall into the "unverified" bucket. This is consistent with the coverage caveat: the method confirms simple genuine patterns, not the absence of sophisticated coordination. Self-deal volume in this window was $0.

**Single-wallet, many-seller, same-day bursts:** A single buyer wallet sends a large number of settlements in one day across many sellers (or one seller repeatedly). Some wallets showed `max_day_burst` values in the hundreds to thousands (e.g., 2,148 settlements in one day from one wallet, 419 from another). Genuine automated agents can run frequently, but bursts of this magnitude directed at a narrow seller set are more consistent with volume inflation than with confirmed external demand, so those wallets do not pass the strict predicate.

**Reported-vs-verified divergence:** When a seller's verified retention is very low (e.g., 1.4%), most of its settlements come from wallets that fail the predicate — typically the burst-pattern wallets above. This is a signal to look closer, not a verdict.

---

## 5. Methodology

**The verified-repeat-buyer predicate (plain English):** A wallet is counted as verified if and only if, over the 30-day window, it satisfies all of the following:

1. It paid **at least 2 distinct sellers** (rules out single-seller dependence).
2. It made payments on **at least 2 distinct calendar days** (rules out single-burst sessions).
3. It is not the same address as a seller it paid (rules out self-dealing).

Wallets passing all three are classified `genuine_strict`. The 453-buyer count uses this strict definition. A looser definition (2,607 wallets) drops condition 1; the strict figure is used throughout as the more conservative and defensible count.

**Verifying seller revenue:** For each seller, only settlements from `genuine_strict` buyers count toward verified revenue. The reported figure counts all settlements regardless of buyer classification.

**Coverage and honest caveats:**

- This analysis covers **one facilitator contract** (`0x8f5cb67b49555e614892b7233cfddebfb746e531`) on Base. Other contracts or chains are not included. The verified buyer count of 453 and verified volume of $1,130.94 are therefore **lower-bound estimates**.
- The method confirms **simple genuine patterns** and removes obvious self-dealing and burst loops. It does not detect sophisticated coordination across many wallets with organic-looking cadence. Some of the "unverified" bucket may be inflation of that harder-to-detect variety; some may be legitimate single-seller power users.
- The 30-day window is a snapshot. Cohorts shift as the ecosystem evolves.

The full, runnable methodology is the `verified_demand.py` module in this repository.

---

## 6. The Paid Layer

This is the free, publicly reproducible view: one facilitator, one window, aggregate cohorts. A paid diligence layer answers a **specific question** — for example, "Is the traction behind Project X real, or inflated?" or "Which sellers have the highest verified retention?" — with custom cohorts, signal screens tuned to your question, and direct analyst follow-up.

Contact **hello@lumenmachines.com**.

---

## 7. No-Advice Disclaimer

*This report is neutral on-chain measurement and classification. It is not investment advice and contains no recommendation to buy, sell, or hold any asset or to invest in any project. Figures are a lower-bound estimate from public Base data.*
