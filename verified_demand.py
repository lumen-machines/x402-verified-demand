"""x402 Verified Demand: measure how much agent-to-agent payment activity on Base
is backed by real, repeat buyers.

Read-only research over public Base data. An x402 settlement is a USDC
`transferWithAuthorization` (EIP-3009) submitted by a *facilitator*; on-chain it
is otherwise indistinguishable from any gasless USDC transfer, so the facilitator
(the tx submitter) is the discriminator that separates x402 traffic from the rest.

The tool separates *verified* volume (from confirmed repeat buyers) from
*unverified* volume — activity that cannot be confirmed as genuine demand, which
may include inflated or circular ("wash") payments but also legitimate
single-seller power users. It is a constructive demand signal, not an accusation.

The pure decode/count logic holds no keys and makes no network calls; a thin
network layer (clearly marked below) issues read-only GETs to a public
explorer/RPC and writes only a gitignored cache under recon/.

CLI:
  scan [days] [cache]        pull + cache facilitator settlements, print the summary
  analyze [cache]            buyer-behaviour breakdown over the cached settlements
  findings [cache] [out]     write the full findings bundle (recon/findings.json)
  dashboard [findings] [out] render the static teaser dashboard from a findings file

All figures are a LOWER BOUND: one facilitator contract, one chain (Base), and a
method that catches simple loops and bursts but not sophisticated multi-wallet
patterns. This is neutral measurement, not investment advice.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

# Known x402 facilitator submitter addresses on Base. The Coinbase CDP relayer is
# ground-truthed against a real on-chain x402 settlement. EXTEND THIS as other
# facilitators (PayAI / thirdweb / Questflow / AnySpend / ...) are enumerated — any
# facilitator NOT listed here is a documented undercount, never a silent gap.
FACILITATORS: set[str] = {
    "0x8f5cb67b49555e614892b7233cfddebfb746e531",  # Coinbase CDP (confirmed)
}

# Default data source: Blockscout's public Base explorer — free, KEYLESS, and
# Etherscan-API-compatible. (Etherscan V2's free tier does NOT cover Base.) Override
# with BUYER_RECON_API_URL; an optional key is read from env only if the chosen
# source needs one. Read-only public data either way.
_BLOCKSCOUT_BASE = "https://base.blockscout.com/api"

# Base mainnet RPC endpoint.
_BASE_RPC = "https://mainnet.base.org"

# Public RPC/explorer endpoints occasionally drop a connection; retry transient
# transport errors a few times before giving up (read-only, safe to repeat).
_HTTP_ATTEMPTS = 3

# USDC on Base mainnet.
USDC_BASE = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
# EIP-3009 transferWithAuthorization(...) function selector.
TRANSFER_WITH_AUTHORIZATION_SELECTOR = "0xe3ee160e"
# keccak("Transfer(address,address,uint256)")
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"

_USDC_DECIMALS = 6


# ----------------------------------------------------------------------------
# Verification methodology (pure functions — the heart of the measurement).
# ----------------------------------------------------------------------------

def genuine_repeat_buyers(
    settlements: list[dict], *, min_sellers: int = 2, min_days: int = 2
) -> set[str]:
    """Wallets meeting the genuine-repeat-buyer predicate: paid >=min_sellers
    distinct sellers on >=min_days distinct days. Self-dealing settlements
    (buyer == seller) are dropped first — paying yourself is not external demand.
    Tighten/loosen the thresholds to report strict vs loose counts.
    """
    sellers_by_buyer: dict[str, set[str]] = {}
    days_by_buyer: dict[str, set[str]] = {}
    for s in settlements:
        buyer, seller = s["buyer"].lower(), s["seller"].lower()
        if buyer == seller:
            continue
        sellers_by_buyer.setdefault(buyer, set()).add(seller)
        days_by_buyer.setdefault(buyer, set()).add(s["day"])

    return {
        buyer
        for buyer, sellers in sellers_by_buyer.items()
        if len(sellers) >= min_sellers and len(days_by_buyer[buyer]) >= min_days
    }


def summarize(
    settlements: list[dict],
    *,
    min_sellers: int = 2,
    min_days: int = 2,
    min_spend_usd: float = 10.0,
    min_diversity_settlements: int = 3,
) -> dict:
    """Headline measurement numbers. Spend and diversity legs are computed ONLY
    over genuine repeat buyers, so unverified volume cannot inflate them. Returns
    strict + loose buyer counts, $10+ spenders, diversity, and the settlement
    total."""
    genuine = genuine_repeat_buyers(settlements, min_sellers=min_sellers, min_days=min_days)
    loose = genuine_repeat_buyers(settlements, min_sellers=1, min_days=min_days)

    spend: dict[str, float] = {}
    count: dict[str, int] = {}
    for s in settlements:
        buyer = s["buyer"].lower()
        if buyer == s["seller"].lower() or buyer not in genuine:
            continue
        spend[buyer] = spend.get(buyer, 0.0) + s["amount_usdc"]
        count[buyer] = count.get(buyer, 0) + 1

    spenders_10usd = sum(1 for b in genuine if spend.get(b, 0.0) >= min_spend_usd)
    diversity = sum(1 for b in genuine if count.get(b, 0) >= min_diversity_settlements)
    return {
        "genuine_strict": len(genuine),
        "genuine_loose": len(loose),
        "spenders_10usd": spenders_10usd,
        "diversity": diversity,
        "total_settlements": len(settlements),
    }


def analyze_buyers(
    settlements: list[dict], *, min_sellers: int = 2, min_days: int = 2, top_n: int = 50
) -> dict:
    """Buyer-behaviour breakdown over genuine repeat buyers: rank by spend and flag
    two patterns that matter for verification — cross-service concentration (>=5
    distinct sellers, a broad-footprint buyer) and same-day burst (max settlements
    in one day, a volume-inflation signal). Per-buyer rows stay local and are never
    published with raw addresses (see build_dashboard)."""
    genuine = genuine_repeat_buyers(settlements, min_sellers=min_sellers, min_days=min_days)

    spend: dict[str, float] = {}
    sellers: dict[str, set[str]] = {}
    days: dict[str, set[str]] = {}
    per_day: dict[tuple[str, str], int] = {}
    for s in settlements:
        buyer = s["buyer"].lower()
        if buyer not in genuine or buyer == s["seller"].lower():
            continue
        spend[buyer] = spend.get(buyer, 0.0) + s["amount_usdc"]
        sellers.setdefault(buyer, set()).add(s["seller"].lower())
        days.setdefault(buyer, set()).add(s["day"])
        per_day[(buyer, s["day"])] = per_day.get((buyer, s["day"]), 0) + 1

    rows = [
        {
            "buyer": b,
            "spend_usd": round(spend[b], 6),
            "settlements": sum(c for (bb, _), c in per_day.items() if bb == b),
            "distinct_sellers": len(sellers[b]),
            "distinct_days": len(days[b]),
            "max_day_burst": max(c for (bb, _), c in per_day.items() if bb == b),
        }
        for b in genuine
    ]
    rows.sort(key=lambda r: r["spend_usd"], reverse=True)
    return {
        "genuine_count": len(genuine),
        "multi_seller_5plus": sum(1 for r in rows if r["distinct_sellers"] >= 5),
        "top_buyers": rows[:top_n],
    }


def seller_leaderboard(settlements: list[dict], *, top_n: int = 20) -> list[dict]:
    """Per-seller revenue, reported vs verified. Reported = every settlement;
    verified = genuine repeat buyers only, self-deals excluded. The gap between
    the two columns is the unverified volume a raw rail dashboard would still
    count as revenue."""
    genuine = genuine_repeat_buyers(settlements)
    reported: dict[str, float] = {}
    verified: dict[str, float] = {}
    buyers: dict[str, set[str]] = {}
    setls: dict[str, int] = {}
    for s in settlements:
        seller = s["seller"].lower()
        buyer = s["buyer"].lower()
        amt = s["amount_usdc"]
        reported[seller] = reported.get(seller, 0.0) + amt
        if buyer != seller and buyer in genuine:
            verified[seller] = verified.get(seller, 0.0) + amt
            buyers.setdefault(seller, set()).add(buyer)
            setls[seller] = setls.get(seller, 0) + 1
    rows = [
        {
            "seller": seller,
            "reported_usd": round(reported[seller], 6),
            "verified_usd": round(verified.get(seller, 0.0), 6),
            "distinct_genuine_buyers": len(buyers.get(seller, set())),
            "genuine_settlements": setls.get(seller, 0),
        }
        for seller in reported
    ]
    rows.sort(key=lambda r: r["verified_usd"], reverse=True)
    return rows[:top_n]


def volume_breakdown(settlements: list[dict]) -> dict:
    """Split total USDC volume into three honest buckets: self-deal (buyer==seller,
    not external demand), verified (over genuine repeat buyers), and unverified
    (everything else — not confirmed genuine, not confirmed inflated).
    max_unverified_pct is the upper bound on non-verified volume; verified_pct is
    the conservative confirmed-demand floor."""
    genuine = genuine_repeat_buyers(settlements)
    total = self_deal = verified_vol = 0.0
    for s in settlements:
        amt = s["amount_usdc"]
        buyer = s["buyer"].lower()
        seller = s["seller"].lower()
        total += amt
        if buyer == seller:
            self_deal += amt
        elif buyer in genuine:
            verified_vol += amt
    unverified = total - self_deal - verified_vol
    return {
        "total_volume_usd": round(total, 6),
        "self_deal_volume_usd": round(self_deal, 6),
        "verified_volume_usd": round(verified_vol, 6),
        "unverified_volume_usd": round(unverified, 6),
        "verified_pct": round(100 * verified_vol / total, 2) if total else 0.0,
        "self_deal_pct": round(100 * self_deal / total, 2) if total else 0.0,
        "max_unverified_pct": round(100 * (total - verified_vol) / total, 2) if total else 0.0,
    }


def build_findings(settlements: list[dict], *, window_days: int = 30) -> dict:
    """One bundle the report + dashboard both read. Contains raw buyer addresses in
    behavior.top_buyers, so it stays in recon/ (gitignored) — anonymize before
    publishing (build_dashboard does)."""
    return {
        "window_days": window_days,
        "summary": summarize(settlements),
        "behavior": analyze_buyers(settlements),
        "seller_leaderboard": seller_leaderboard(settlements),
        "volume_breakdown": volume_breakdown(settlements),
        "facilitators": sorted(FACILITATORS),
    }


def _short_addr(addr: str) -> str:
    """Shorten a 0x address for public display (0x325b…d430). Short fixture
    addresses (<=12 chars) are left as-is."""
    return addr if len(addr) <= 12 else f"{addr[:6]}…{addr[-4:]}"


def build_dashboard(findings: dict, *, contact: str = "hello@lumenmachines.com",
                    teaser_n: int = 3) -> str:
    """Static, committable HTML. Plain-language "verified vs reported" framing.
    A TEASER by design: shows aggregates + only the top `teaser_n` sellers with
    addresses shortened, and withholds the full ranking. Deliberately omits
    behavior.top_buyers so no raw buyer wallet is ever published."""
    s = findings["summary"]
    vb = findings["volume_breakdown"]
    board = findings["seller_leaderboard"]
    teaser = board[:teaser_n]
    withheld = max(0, len(board) - teaser_n)
    rows = "".join(
        f"<tr><td>{_short_addr(r['seller'])}</td><td>${r['reported_usd']:.2f}</td>"
        f"<td>${r['verified_usd']:.2f}</td><td>{r['distinct_genuine_buyers']}</td></tr>"
        for r in teaser
    )
    more = (
        f'<p><small>+ {withheld} more sellers in the full diligence report.</small></p>'
        if withheld else ""
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>x402 Verified Demand: How Much Is Backed by Real Buyers?</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:820px;margin:2rem auto;padding:0 1rem}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ddd;padding:.4rem .6rem;text-align:left}}
.kpi{{display:flex;gap:1.5rem;flex-wrap:wrap}}.kpi div{{background:#f6f6f6;border-radius:8px;padding:1rem}}
.cta{{display:inline-block;background:#111;color:#fff;padding:.7rem 1.1rem;border-radius:8px;
text-decoration:none;margin-top:1.5rem}}small{{color:#666}}</style></head><body>
<h1>x402 Verified Demand</h1>
<p><small>An independent look at agent-to-agent payments on Base, showing how much
activity is backed by real, repeat buyers. These are conservative numbers — a
<strong>lower bound</strong> from one payment network ({len(findings["facilitators"])} scanned)
over {findings["window_days"]} days. Data, not advice.</small></p>
<div class="kpi">
  <div><strong>{s["genuine_strict"]}</strong><br>Verified repeat buyers</div>
  <div><strong>{vb["verified_pct"]}%</strong><br>Share of payments verified</div>
  <div><strong>{vb["max_unverified_pct"]}%</strong><br>Unverified or inflated</div>
  <div><strong>{s["spenders_10usd"]}</strong><br>Buyers spending $10+</div>
</div>
<h2>Which sellers earn verified revenue (top {teaser_n})</h2>
<p><small>Reported = every on-chain payment (what a raw dashboard shows). Verified =
payments from confirmed repeat buyers only. The rest is unverified — not
necessarily wash.</small></p>
<table><thead><tr><th>Seller</th><th>Reported</th><th>Verified</th><th>Real buyers</th></tr></thead>
<tbody>{rows}</tbody></table>
{more}
<a class="cta" href="mailto:{contact}?subject=x402%20diligence%20report">Get the full seller diligence report &rarr;</a>
</body></html>
"""


# ----------------------------------------------------------------------------
# On-chain decode (pure): turn raw txs into settlements.
# ----------------------------------------------------------------------------

def _topic_to_address(topic: str) -> str:
    """A 32-byte word (log topic or ABI arg) holds a 20-byte address in its low bytes."""
    return "0x" + topic[-40:].lower()


def decode_settlement_from_calldata(tx: dict) -> dict | None:
    """Decode an x402 settlement straight from transferWithAuthorization calldata,
    or None if the tx is not one. The first three ABI args are (from=buyer,
    to=seller, value), so a single explorer txlist row carries everything — no
    per-tx receipt fetch needed."""
    to = (tx.get("to") or "").lower()
    data = tx.get("input") or ""
    if to != USDC_BASE or data[:10].lower() != TRANSFER_WITH_AUTHORIZATION_SELECTOR:
        return None

    args = data[10:]  # strip "0x" + 4-byte selector
    if len(args) < 192:  # need at least 3 x 32-byte words
        return None
    return {
        "buyer": _topic_to_address(args[0:64]),
        "seller": _topic_to_address(args[64:128]),
        "amount_usdc": int(args[128:192], 16) / 10**_USDC_DECIMALS,
        "facilitator": (tx.get("from") or "").lower(),
        "block": int(tx["blockNumber"], 16),
    }


def settlements_from_txlist(rows: list[dict], facilitators: set[str]) -> list[dict]:
    """Filter an explorer account txlist down to x402 settlements submitted by a
    KNOWN facilitator, attaching a UTC calendar day from each row's timeStamp.
    The known-facilitator filter is what distinguishes x402 from other gasless
    USDC transfers."""
    known = {f.lower() for f in facilitators}
    out: list[dict] = []
    for row in rows:
        if (row.get("from") or "").lower() not in known:
            continue
        s = decode_settlement_from_calldata(row)
        if s is None:
            continue
        s["day"] = datetime.fromtimestamp(int(row["timeStamp"]), tz=UTC).strftime(
            "%Y-%m-%d"
        )
        out.append(s)
    return out


def decode_settlement(tx: dict, receipt: dict) -> dict | None:
    """Decode a raw RPC tx + receipt into an x402 settlement, or None if the tx is
    not a USDC transferWithAuthorization. The facilitator is the tx submitter
    (`from`); whether it is a *known* facilitator is left to the caller."""
    to = (tx.get("to") or "").lower()
    selector = (tx.get("input") or "")[:10].lower()
    if to != USDC_BASE or selector != TRANSFER_WITH_AUTHORIZATION_SELECTOR:
        return None

    transfer = next(
        (
            log
            for log in receipt.get("logs", [])
            if (log.get("address") or "").lower() == USDC_BASE
            and log.get("topics", [None])[0] == TRANSFER_TOPIC
        ),
        None,
    )
    if transfer is None:
        return None

    topics = transfer["topics"]
    value = int(transfer["data"], 16)
    return {
        "buyer": _topic_to_address(topics[1]),
        "seller": _topic_to_address(topics[2]),
        "amount_usdc": value / 10**_USDC_DECIMALS,
        "facilitator": (tx.get("from") or "").lower(),
        "block": int(tx["blockNumber"], 16),
    }


# ----------------------------------------------------------------------------
# Text reports.
# ----------------------------------------------------------------------------

def format_report(report: dict, *, facilitator_count: int, window_days: int) -> str:
    return "\n".join([
        "=== x402 verified-demand measurement ===",
        f"window: last {window_days}d   facilitators scanned: {facilitator_count}",
        f"x402 settlements (known facilitators): {report['total_settlements']}",
        f"genuine repeat buyers  strict: {report['genuine_strict']}"
        f"   loose: {report['genuine_loose']}",
        f"buyers spending >=$10:  {report['spenders_10usd']}",
        f"buyer diversity (>=3 settlements): {report['diversity']}",
        "",
        "Caveat: facilitator coverage is a stated lower bound — extend FACILITATORS "
        "to tighten it. The method confirms simple genuine-demand patterns; "
        "unverified volume is not necessarily inflated.",
    ])


def format_behavior(b: dict, *, show: int = 25) -> str:
    lines = [
        "",
        "=== buyer behaviour (genuine repeat buyers) ===",
        f"genuine buyers: {b['genuine_count']}   "
        f"paying >=5 distinct sellers: {b['multi_seller_5plus']}",
        "top buyers by spend  (buyer  spend$  setls  sellers  days  maxBurst):",
    ]
    for r in b["top_buyers"][:show]:
        lines.append(
            f"  {r['buyer']}  ${r['spend_usd']:.2f}  {r['settlements']}  "
            f"{r['distinct_sellers']}  {r['distinct_days']}  {r['max_day_burst']}"
        )
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# Network I/O boundary (the only impure part; not unit-tested with live network —
# the pure decode/count logic above carries the tests). Read-only: GET/POST to a
# public explorer/RPC. No keys held, no writes except the gitignored recon/ cache.
# ----------------------------------------------------------------------------

def _parse_block_number(result) -> int:
    """getblocknobytime returns a bare string (Etherscan) or a nested
    {blockNumber} (Blockscout). Normalize both to int."""
    if isinstance(result, dict):
        return int(result["blockNumber"])
    return int(result)


def _get(params: dict, api_key: str = "", *, base_url: str = _BLOCKSCOUT_BASE) -> dict:
    import httpx

    q = dict(params)
    if api_key:
        q["apikey"] = api_key
    for attempt in range(_HTTP_ATTEMPTS):
        try:
            r = httpx.get(base_url, params=q, timeout=30.0)
            r.raise_for_status()
            return r.json()
        except httpx.TransportError:
            if attempt == _HTTP_ATTEMPTS - 1:
                raise
            time.sleep(0.5 * (attempt + 1))


def block_at_or_before(ts: int, api_key: str = "", *, base_url: str = _BLOCKSCOUT_BASE) -> int:
    """Block number at or before a unix timestamp (explorer getblocknobytime)."""
    data = _get(
        {"module": "block", "action": "getblocknobytime", "timestamp": ts, "closest": "before"},
        api_key,
        base_url=base_url,
    )
    return _parse_block_number(data["result"])


def fetch_facilitator_txs(
    address: str,
    api_key: str = "",
    *,
    start_block: int,
    end_block: int = 99_999_999,
    base_url: str = _BLOCKSCOUT_BASE,
    max_pages: int = 1000,
) -> list[dict]:
    """All outbound txs of a facilitator address in a block range, via paginated
    txlist (10k rows/page; advance start_block past the last page). Read-only."""
    rows: list[dict] = []
    cursor = start_block
    for _ in range(max_pages):
        data = _get(
            {
                "module": "account",
                "action": "txlist",
                "address": address,
                "startblock": cursor,
                "endblock": end_block,
                "sort": "asc",
                "offset": 10000,
                "page": 1,
            },
            api_key,
            base_url=base_url,
        )
        page = data.get("result") or []
        if not isinstance(page, list) or not page:
            break
        rows.extend(page)
        if len(page) < 10000:
            break
        cursor = int(page[-1]["blockNumber"]) + 1
        time.sleep(0.25)  # be polite to the free tier
    return rows


# Buyer data stays out of git (see .gitignore: recon/). Never commit raw wallets.
_DEFAULT_CACHE = "recon/settlements.json"


def _scan(window_days: int, cache_path: str) -> int:
    import os

    # Default source (Blockscout) is keyless. A key is optional and only used if the
    # source needs one; read from env, never required.
    api_key = (
        os.environ.get("BUYER_RECON_API_KEY") or os.environ.get("BASESCAN_API_KEY") or ""
    ).strip()
    base_url = os.environ.get("BUYER_RECON_API_URL", _BLOCKSCOUT_BASE)

    now = int(time.time())
    start_block = block_at_or_before(now - window_days * 86400, api_key, base_url=base_url)
    cutoff_day = datetime.fromtimestamp(now - window_days * 86400, tz=UTC).strftime("%Y-%m-%d")

    all_rows: list[dict] = []
    for fac in sorted(FACILITATORS):
        all_rows.extend(
            fetch_facilitator_txs(fac, api_key, start_block=start_block, base_url=base_url)
        )

    settlements = [
        s for s in settlements_from_txlist(all_rows, FACILITATORS) if s["day"] >= cutoff_day
    ]
    Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
    Path(cache_path).write_text(json.dumps(settlements))

    report = summarize(settlements)
    print(format_report(report, facilitator_count=len(FACILITATORS), window_days=window_days))
    print(f"\ncached {len(settlements)} settlements -> {cache_path}")
    print(f"behaviour: python -m verified_demand analyze {cache_path}")
    return 0


def _analyze(cache_path: str) -> int:
    settlements = json.loads(Path(cache_path).read_text())
    print(format_report(summarize(settlements), facilitator_count=len(FACILITATORS), window_days=30))
    print(format_behavior(analyze_buyers(settlements)))
    return 0


def _findings(cache_path: str, out_path: str) -> int:
    settlements = json.loads(Path(cache_path).read_text())
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(build_findings(settlements), indent=2))
    print(f"wrote findings ({len(settlements)} settlements) -> {out_path}")
    return 0


def _dashboard(findings_path: str, out_path: str) -> int:
    findings = json.loads(Path(findings_path).read_text())
    Path(out_path).write_text(build_dashboard(findings))
    print(f"wrote dashboard -> {out_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "scan"
    if cmd == "analyze":
        return _analyze(argv[1] if len(argv) > 1 else _DEFAULT_CACHE)
    if cmd == "findings":
        return _findings(
            argv[1] if len(argv) > 1 else _DEFAULT_CACHE,
            argv[2] if len(argv) > 2 else "recon/findings.json",
        )
    if cmd == "dashboard":
        return _dashboard(
            argv[1] if len(argv) > 1 else "recon/findings.json",
            argv[2] if len(argv) > 2 else "dashboard.html",
        )
    # default: scan [days] [cache]
    window_days = int(argv[0]) if argv and argv[0].isdigit() else 30
    cache_path = argv[1] if len(argv) > 1 and not argv[1].isdigit() else _DEFAULT_CACHE
    return _scan(window_days, cache_path)


if __name__ == "__main__":
    raise SystemExit(main())
