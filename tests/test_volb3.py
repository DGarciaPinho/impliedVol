from datetime import date
from pathlib import Path

import polars as pl
import pytest

from volb3.chain import load_chain
from volb3.cotahist import CotahistError, parse_lines, parse_record

# Linhas reais do COTAHIST de 23/12/2026.
QUOTES = (Path(__file__).parent / "quotes.txt").read_bytes().splitlines(keepends=True)


def as_file(quotes, declared=None):
    declared = len(quotes) if declared is None else declared
    header = b"00COTAHIST.2026BOVESPA 20261223".ljust(245) + b"\r\n"
    trailer = f"99COTAHIST.2026BOVESPA 20261223{declared:011d}".encode().ljust(245) + b"\r\n"
    return [header, *quotes, trailer]


def find(ticker):
    return next(q for q in QUOTES if q[12:24].strip() == ticker.encode())


def test_option_fields():
    row = parse_record(find("BOVAA160"))
    assert row["date"] == date(2026, 12, 23)
    assert row["expiry"] == date(2027, 1, 15)
    assert (row["strike"], row["last"]) == (160.0, 6.35)
    assert (row["bid"], row["ask"]) == (6.09, 6.35)
    assert (row["trades"], row["quantity"]) == (5304, 333935)
    assert row["european"] is True


def test_missing_offer_is_null_not_zero():
    raw = bytearray(find("BOVAA160"))
    raw[121:134] = b"0" * 13
    assert parse_record(bytes(raw))["bid"] is None


def test_american_option_has_no_suffix():
    raw = find("BOVAA160").replace(b"BOVAE ", b"BOVA  ")
    assert parse_record(raw)["european"] is False


def test_accent_in_utf8_does_not_shift_fields():
    original = find("BOVAA160")
    accented = original.replace(b"CI        000R$", "CÊ        000R$".encode())
    assert len(accented) == len(original) + 1
    assert parse_record(accented) == parse_record(original)


def test_options_are_matched_by_isin():
    df = parse_lines(as_file(QUOTES), "PETR4")
    assert set(df["isin"]) == {"BRPETRACNPR6"}
    assert df.height == 2  # o ativo e a única opção sobre PETR4


@pytest.mark.parametrize("extra", [0, 2])
def test_both_trailer_conventions(extra):
    assert parse_lines(as_file(QUOTES, len(QUOTES) + extra), "BOVA11").height == 4


@pytest.mark.parametrize(
    "lines",
    [as_file(QUOTES)[:-1], as_file(QUOTES, len(QUOTES) + 5), as_file([QUOTES[0][:200]])],
    ids=["sem rodapé", "contagem errada", "linha curta"],
)
def test_corrupted_file_is_rejected(lines):
    with pytest.raises(CotahistError):
        parse_lines(lines, "BOVA11")


def test_unsupported_quote_factor_is_rejected():
    raw = bytearray(find("BOVAA160"))
    raw[210:217] = b"0001000"
    with pytest.raises(CotahistError):
        parse_record(bytes(raw))


def test_chain_joins_spot(tmp_path):
    (tmp_path / "BOVA11").mkdir()
    parse_lines(as_file(QUOTES), "BOVA11").write_parquet(tmp_path / "BOVA11" / "2026.parquet")
    chain = load_chain(tmp_path, "BOVA11")
    row = chain.row(by_predicate=pl.col("ticker") == "BOVAA160", named=True)
    assert chain.height == 3
    assert (row["kind"], row["spot"], row["calendar_days"]) == ("call", 164.69, 23)
    assert row["mid"] == pytest.approx(6.22)
