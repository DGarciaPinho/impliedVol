import io
import urllib.error
import zipfile
from datetime import date
from email.message import Message
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from volb3 import download
from volb3.calendar import business_days, easter, holidays
from volb3.rates import RatesError, discount_factors, parse_lines, read_zip

# Linhas reais do TaxaSwap de 23/12/2026: vértices DI x pré e uma linha de outra curva.
LINES = (Path(__file__).parent / "rates.txt").read_bytes().splitlines(keepends=True)
DAY = date(2026, 12, 23)


def count(start, end):
    return business_days(np.array([start]), np.array([end]))[0]


def points(*days):
    return pl.DataFrame({"date": [DAY] * len(days), "business_days": list(days)})


@pytest.mark.parametrize(
    "day", [date(2000, 4, 23), date(2024, 3, 31), date(2025, 4, 20), date(2026, 4, 5)]
)
def test_easter(day):
    assert easter(day.year) == day


def test_movable_and_recent_holidays():
    assert {date(2026, 2, 16), date(2026, 2, 17), date(2026, 4, 3), date(2026, 6, 4)} <= set(
        holidays(2026)
    )
    assert date(2023, 11, 20) not in holidays(2023)
    assert date(2024, 11, 20) in holidays(2024)


def test_days_without_trading_still_count():
    # 24 e 31/12 não tiveram pregão em 2025, mas são dias úteis bancários.
    assert count(date(2025, 12, 23), date(2026, 1, 2)) == 6


def test_calendar_agrees_with_b3():
    curve = parse_lines(LINES)
    ends = np.datetime64(DAY) + curve["calendar_days"].to_numpy()
    starts = np.full(len(ends), np.datetime64(DAY))
    assert business_days(starts, ends).tolist() == curve["business_days"].to_list()


def test_parse_first_vertex_and_ignores_other_curves():
    curve = parse_lines(LINES)
    assert curve.height == len(LINES) - 1
    assert curve.row(0) == (DAY, 1, 1, 0.1365)


def test_reads_nested_zip(tmp_path):
    inner, target = io.BytesIO(), tmp_path / "TS261223.zip"
    with zipfile.ZipFile(inner, "w") as archive:
        archive.writestr("TaxaSwap.txt", b"".join(LINES))
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("TS261223.ex_", inner.getvalue())
    assert read_zip(target).equals(parse_lines(LINES))


def test_discount_at_vertex_uses_b3_rate():
    vertex = parse_lines(LINES).filter(pl.col("business_days") == 15).row(0, named=True)
    result = discount_factors(points(15), parse_lines(LINES))["discount"][0]
    assert result == pytest.approx((1 + vertex["rate"]) ** (-15 / 252), rel=1e-14)


def test_interpolation_is_flat_forward():
    curve = pl.DataFrame(
        {"date": [DAY] * 2, "calendar_days": [14, 28], "business_days": [10, 20]}
    ).with_columns(pl.Series("rate", [0.10, 0.14]))
    d10, d15, d20 = discount_factors(points(10, 15, 20), curve)["discount"]
    assert d15 / d10 == pytest.approx(d20 / d15)


def test_no_extrapolation_and_zero_days():
    last = parse_lines(LINES)["business_days"].max()
    result = discount_factors(points(0, last, last + 1), parse_lines(LINES))["discount"]
    assert result[0] == 1.0
    assert result[1] is not None
    assert result[2] is None


def test_missing_curve_is_an_error():
    other_day = points(15).with_columns(pl.lit(date(2026, 12, 22)).alias("date"))
    with pytest.raises(RatesError, match="2026-12-22"):
        discount_factors(other_day, parse_lines(LINES))


def test_download_waits_when_rate_limited(monkeypatch):
    headers = Message()
    headers["Retry-After"] = "7"
    answers = [urllib.error.HTTPError("u", 429, "", headers, None), "ok"]
    waits = []

    def fake_open(url, timeout):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(download.urllib.request, "urlopen", fake_open)
    monkeypatch.setattr(download.time, "sleep", waits.append)
    assert download._open("u") == "ok"
    assert waits == [7]


def test_error_page_is_not_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(download, "_open", lambda url: io.BytesIO(b"<html>erro</html>"))
    with pytest.raises(OSError):
        download.fetch_year(2026, tmp_path)
    assert list(tmp_path.iterdir()) == []
