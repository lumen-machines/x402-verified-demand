"""Tests for the x402 verified-demand methodology + settlement decoder.

The pure functions (decode, classify, aggregate) carry the suite; the network
layer is not unit-tested with a live connection, per convention. The decode tests
run against a synthetic settlement fixture (fixtures/x402_settlement.json) whose
two independent decode paths — calldata and Transfer log — must agree.
"""
import json
from pathlib import Path

from verified_demand import (
    USDC_BASE,
    _parse_block_number,
    analyze_buyers,
    build_dashboard,
    build_findings,
    decode_settlement,
    decode_settlement_from_calldata,
    genuine_repeat_buyers,
    seller_leaderboard,
    settlements_from_txlist,
    summarize,
    volume_breakdown,
)

_FIXTURES = Path(__file__).parent / "fixtures"
_BUYER = "0x1111111111111111111111111111111111111111"
_SELLER = "0x2222222222222222222222222222222222222222"
_FAC = "0x8f5cb67b49555e614892b7233cfddebfb746e531"


def _s(buyer, seller, day, amount=0.05):
    return {"buyer": buyer, "seller": seller, "day": day, "amount_usdc": amount}


def _load(name: str) -> dict:
    return json.loads((_FIXTURES / name).read_text())


# ---- on-chain decode --------------------------------------------------------

def test_decodes_settlement_from_tx_and_receipt():
    """A USDC transferWithAuthorization decodes to its buyer/seller/amount/
    facilitator from the raw tx + receipt."""
    fx = _load("x402_settlement.json")

    s = decode_settlement(fx["tx"], fx["receipt"])

    assert s is not None
    assert s["buyer"] == _BUYER
    assert s["seller"] == _SELLER
    assert s["amount_usdc"] == 0.25
    assert s["facilitator"] == _FAC


def test_ignores_plain_usdc_transfer_not_eip3009():
    """A normal USDC transfer (selector 0xa9059cbb) is not an x402 settlement —
    decoding it must return None, or non-x402 traffic inflates the buyer count."""
    tx = {
        "to": USDC_BASE,
        "input": "0xa9059cbb0000000000000000000000000000000000000000000000000000000000000000",
        "from": "0xdeadbeef",
        "blockNumber": "0x1",
    }
    assert decode_settlement(tx, {"logs": []}) is None


def test_calldata_decoder_agrees_with_log_decoder():
    """An x402 settlement's buyer/seller/amount live in the transferWithAuthorization
    calldata AND in the Transfer log. The two independent decode paths must agree."""
    fx = _load("x402_settlement.json")

    by_calldata = decode_settlement_from_calldata(fx["tx"])
    by_logs = decode_settlement(fx["tx"], fx["receipt"])

    assert by_calldata is not None
    assert by_calldata["buyer"] == by_logs["buyer"]
    assert by_calldata["seller"] == by_logs["seller"]
    assert by_calldata["amount_usdc"] == by_logs["amount_usdc"]
    assert by_calldata["facilitator"] == by_logs["facilitator"]


def test_settlements_from_txlist_keeps_only_known_facilitator_x402():
    """The scanner filters an explorer txlist down to x402 settlements from KNOWN
    facilitators, attaching a calendar day from the row timestamp. Non-x402 rows and
    unknown-submitter rows are dropped (the facilitator filter is the discriminator)."""
    fx = _load("x402_settlement.json")
    ts = "1780272000"  # 2026-06-01T00:00:00Z
    real = {**fx["tx"], "timeStamp": ts}
    plain_transfer = {
        "from": _FAC,
        "to": USDC_BASE,
        "input": "0xa9059cbb" + "0" * 128,
        "blockNumber": "0x1",
        "timeStamp": ts,
    }
    other_submitter = {**fx["tx"], "from": "0xnotafacilitator", "timeStamp": ts}

    out = settlements_from_txlist([real, plain_transfer, other_submitter], {_FAC})

    assert len(out) == 1
    assert out[0]["facilitator"] == _FAC
    assert out[0]["day"] == "2026-06-01"
    assert out[0]["seller"] == _SELLER


def test_parse_block_number_handles_both_explorer_shapes():
    """getblocknobytime returns a bare string on Etherscan but a nested
    {blockNumber} on Blockscout. Both must parse to the same int."""
    assert _parse_block_number("12345") == 12345
    assert _parse_block_number({"blockNumber": "678"}) == 678


# ---- verification predicate -------------------------------------------------

def test_genuine_repeat_buyer_needs_multiple_sellers_and_days():
    """Canonical predicate: a genuine repeat buyer paid >=2 distinct sellers on
    >=2 distinct days. This is what filters most leaderboard gaming."""
    settlements = [
        _s("0xA", "0xS1", "2026-06-01"),
        _s("0xA", "0xS2", "2026-06-02"),  # A: 2 sellers, 2 days -> genuine
        _s("0xB", "0xS1", "2026-06-01"),
        _s("0xB", "0xS1", "2026-06-01"),  # B: same seller, same day -> not genuine
        _s("0xC", "0xS1", "2026-06-03"),
        _s("0xC", "0xS2", "2026-06-03"),  # C: 2 sellers, 1 day -> not genuine (strict)
    ]

    genuine = genuine_repeat_buyers(settlements, min_sellers=2, min_days=2)

    assert genuine == {"0xa"}  # addresses normalized to lowercase


def test_genuine_repeat_buyer_excludes_self_dealing():
    """A wallet paying itself is not external demand; it must never count, even if
    it otherwise spreads across days."""
    settlements = [
        _s("0xSELF", "0xSELF", "2026-06-01"),
        _s("0xSELF", "0xSELF", "2026-06-02"),
        _s("0xSELF", "0xOTHER", "2026-06-03"),
    ]
    assert genuine_repeat_buyers(settlements, min_sellers=2, min_days=2) == set()


def test_summarize_reports_metrics_over_genuine_buyers():
    """summarize ties it together: genuine count, $10+ spenders, diversity — all
    computed over genuine repeat buyers so unverified volume can't inflate the
    spend legs."""
    settlements = [
        _s("0xA", "0xS1", "2026-06-01", 6.0),
        _s("0xA", "0xS2", "2026-06-02", 6.0),  # A: genuine, $12, 2 settlements
        _s("0xB", "0xS1", "2026-06-01", 50.0),
        _s("0xB", "0xS1", "2026-06-01", 50.0),  # B: not genuine (1 seller, 1 day)
    ]

    rep = summarize(settlements, min_diversity_settlements=2)

    assert rep["genuine_strict"] == 1
    assert rep["spenders_10usd"] == 1  # only A; B's $100 is unverified, excluded
    assert rep["diversity"] == 1
    assert rep["total_settlements"] == 4


def test_analyze_buyers_ranks_spenders_and_flags_concentration_and_burst():
    """Behaviour analysis: rank genuine buyers by spend, flag cross-service
    concentration (>=5 sellers) and same-day burst (volume-inflation signal)."""
    settlements = [
        _s("0xA", "0xS1", "2026-06-01", 10.0),
        _s("0xA", "0xS2", "2026-06-01", 10.0),
        _s("0xA", "0xS3", "2026-06-01", 5.0),  # 3 settlements same day = burst 3
        _s("0xA", "0xS4", "2026-06-02", 3.0),
        _s("0xA", "0xS5", "2026-06-02", 2.0),  # A: 5 sellers, 2 days, $30
        _s("0xB", "0xS1", "2026-06-01", 0.5),
        _s("0xB", "0xS2", "2026-06-02", 0.5),  # B: genuine but tiny
    ]

    rep = analyze_buyers(settlements, min_sellers=2, min_days=2, top_n=10)

    assert rep["genuine_count"] == 2
    assert rep["multi_seller_5plus"] == 1  # only A pays >=5 sellers
    top = rep["top_buyers"]
    assert top[0]["buyer"] == "0xa"  # highest spender first
    assert top[0]["spend_usd"] == 30.0
    assert top[0]["distinct_sellers"] == 5
    assert top[0]["distinct_days"] == 2
    assert top[0]["max_day_burst"] == 3


# ---- aggregation: leaderboard, volume, findings, dashboard ------------------

# 2 genuine repeat buyers, 1 self-dealer (not external demand), 1 non-genuine one-off.
_MVP_SETTLEMENTS = [
    {"buyer": "0xbuyer1", "seller": "0xsellerA", "day": "2026-06-01", "amount_usdc": 1.0},
    {"buyer": "0xbuyer1", "seller": "0xsellerB", "day": "2026-06-02", "amount_usdc": 1.0},
    {"buyer": "0xbuyer2", "seller": "0xsellerA", "day": "2026-06-01", "amount_usdc": 2.0},
    {"buyer": "0xbuyer2", "seller": "0xsellerB", "day": "2026-06-02", "amount_usdc": 2.0},
    {"buyer": "0xsellerA", "seller": "0xsellerA", "day": "2026-06-01", "amount_usdc": 99.0},  # self-deal
    {"buyer": "0xoneoff", "seller": "0xsellerA", "day": "2026-06-03", "amount_usdc": 50.0},   # non-genuine
]


def test_seller_leaderboard_separates_verified_from_unverified_volume():
    rows = seller_leaderboard(_MVP_SETTLEMENTS, top_n=10)
    by_seller = {r["seller"]: r for r in rows}
    a = by_seller["0xsellera"]
    # verified = genuine buyers only, excluding self-deal: buyer1 $1 + buyer2 $2
    assert a["verified_usd"] == 3.0
    # reported includes the $99 self-deal and the $50 one-off
    assert a["reported_usd"] == 152.0
    assert a["distinct_genuine_buyers"] == 2
    assert [r["seller"] for r in rows][:2] == ["0xsellera", "0xsellerb"]


def test_volume_breakdown_splits_self_deal_verified_unverified():
    vb = volume_breakdown(_MVP_SETTLEMENTS)
    assert vb["total_volume_usd"] == 155.0
    assert vb["self_deal_volume_usd"] == 99.0       # buyer == seller
    assert vb["verified_volume_usd"] == 6.0         # buyer1 (1+1) + buyer2 (2+2)
    assert vb["unverified_volume_usd"] == 50.0      # the one-off, neither self nor verified
    assert vb["verified_pct"] == round(100 * 6.0 / 155.0, 2)
    assert vb["max_unverified_pct"] == round(100 * (155.0 - 6.0) / 155.0, 2)


def test_build_findings_bundles_every_section():
    f = build_findings(_MVP_SETTLEMENTS, window_days=30)
    assert f["window_days"] == 30
    assert f["summary"]["genuine_strict"] == 2          # buyer1, buyer2
    assert f["volume_breakdown"]["verified_volume_usd"] == 6.0
    assert f["seller_leaderboard"][0]["seller"] == "0xsellera"
    assert "multi_seller_5plus" in f["behavior"]
    assert isinstance(f["facilitators"], list)


def test_dashboard_renders_metrics_without_leaking_buyer_wallets():
    findings = build_findings(_MVP_SETTLEMENTS)
    html = build_dashboard(findings, contact="hello@example.com")
    assert "Verified repeat buyers" in html
    assert "lower bound" in html.lower()       # coverage caveat present
    assert "0xsellera" in html                 # short fixture seller shown (public)
    assert "diligence report" in html.lower()  # CTA (marketing, not advice)
    assert "hello@example.com" in html
    # never leaks a raw buyer wallet from behavior.top_buyers
    for row in findings["behavior"]["top_buyers"]:
        assert row["buyer"] not in html


def test_dashboard_teaser_caps_at_three_and_shortens_real_addresses():
    """Public dashboard is a teaser: top 3 sellers only, addresses shortened, the
    rest withheld. Real 42-char addresses are never printed in full."""
    sellers = ["0x" + c * 40 for c in "abcde"]  # 5 full-length addresses
    findings = {
        "window_days": 30,
        "summary": {"genuine_strict": 5, "spenders_10usd": 1},
        "volume_breakdown": {"verified_pct": 5.0, "max_unverified_pct": 95.0},
        "facilitators": ["0xfac"],
        "behavior": {"top_buyers": []},
        "seller_leaderboard": [
            {"seller": a, "reported_usd": 100.0, "verified_usd": 10.0,
             "distinct_genuine_buyers": 2}
            for a in sellers
        ],
    }
    html = build_dashboard(findings)
    shown = [a for a in sellers if f"{a[:6]}…{a[-4:]}" in html]
    assert len(shown) == 3                       # only top 3 teased
    for a in sellers:
        assert a not in html                     # full address never printed
    assert "2 more" in html                      # 5 - 3 withheld, advertised as paid
