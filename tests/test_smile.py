from datetime import date

import polars as pl
import pytest

from volb3 import _engine
from volb3.smile import implied_forwards, smile, usable_quotes

RATE, DAYS, FORWARD, VOL = 0.14, 15, 165.3, 0.18  # DAYS em dias úteis
CURVE = pl.DataFrame(
    {"date": [date(2026, 12, 23)], "calendar_days": [365], "business_days": [252], "rate": [RATE]}
)


def make_chain(strikes=range(150, 181, 5), half_spread=0.02):
    years = DAYS / 252
    discount = (1 + RATE) ** -years
    rows = []
    for strike in strikes:
        for kind in ("call", "put"):
            mid = float(_engine.black76(FORWARD, strike, VOL, years, discount, kind == "call"))
            rows.append(
                {
                    "date": date(2026, 12, 23),
                    "expiry": date(2027, 1, 15),
                    "kind": kind,
                    "strike": float(strike),
                    "european": True,
                    "has_quote": True,
                    "is_traded": True,
                    "bid": mid - half_spread,
                    "ask": mid + half_spread,
                    "mid": mid,
                }
            )
    return pl.DataFrame(rows)


def shift(chain, kind, strike, amount):
    hit = (pl.col("kind") == kind) & (pl.col("strike") == strike)
    return chain.with_columns(
        pl.when(hit).then(pl.col(c) + amount).otherwise(pl.col(c)).alias(c)
        for c in ("bid", "ask", "mid")
    )


def test_recovers_forward_and_flat_smile():
    result = smile(make_chain(), CURVE)
    assert result["forward"].unique().to_list() == pytest.approx([FORWARD])
    assert result.height == 7  # uma opção por strike: só o lado OTM
    assert result["iv"].to_list() == pytest.approx([VOL] * 7)
    assert (result["iv_ask"] > result["iv"]).all()


def test_one_stale_pair_does_not_move_forward():
    chain = shift(make_chain(), "call", 155.0, 3.0)
    forwards = implied_forwards(usable_quotes(chain, CURVE)).row(0, named=True)
    assert forwards["forward"] == pytest.approx(FORWARD)
    assert forwards["pairs_consistent"] == pytest.approx(6 / 7)


def test_wide_spreads_and_american_options_are_left_out():
    wide = make_chain(half_spread=2.0)
    assert smile(wide, CURVE).is_empty()
    american = make_chain().with_columns(pl.lit(False).alias("european"))
    assert smile(american, CURVE).is_empty()


def test_too_few_pairs_gives_no_forward():
    assert smile(make_chain(strikes=(160, 165)), CURVE).is_empty()
