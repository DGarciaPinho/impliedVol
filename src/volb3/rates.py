"""Curva DI x pré da B3 e fatores de desconto."""

import io
import zipfile
from collections.abc import Iterable
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from volb3.calendar import BUSINESS_DAYS_PER_YEAR

CURVE_CODE = b"PRE  "  # DI x pré
RECORD_LENGTH = 72
SCHEMA = {
    "date": pl.Date,
    "calendar_days": pl.Int64,
    "business_days": pl.Int64,
    "rate": pl.Float64,  # efetiva anual, base 252: 0.1365 = 13,65% a.a.
}


class RatesError(ValueError):
    """O arquivo não segue o formato esperado, ou falta a curva de um dia."""


def parse_lines(lines: Iterable[bytes]) -> pl.DataFrame:
    rows = []
    for raw in lines:
        if raw[21:26] != CURVE_CODE:
            continue
        line = raw.rstrip(b"\r\n").decode("latin-1")
        if len(line) != RECORD_LENGTH:
            raise RatesError(f"linha com {len(line)} caracteres, esperados {RECORD_LENGTH}")
        rows.append(
            {
                "date": date(int(line[11:15]), int(line[15:17]), int(line[17:19])),
                "calendar_days": int(line[41:46]),
                "business_days": int(line[46:51]),
                "rate": int(line[51:66]) / 1e9,  # 7 casas decimais, em %
            }
        )
    if not rows:
        raise RatesError("curva DI x pré não encontrada no arquivo")
    return pl.DataFrame(rows, schema=SCHEMA).sort("date", "business_days")


def read_zip(path: Path) -> pl.DataFrame:
    """O download é um zip com um executável autoextraível, que também é um zip.

    Lemos os dois como zip: nada baixado é executado.
    """
    with zipfile.ZipFile(path) as outer:
        inner = io.BytesIO(outer.read(outer.namelist()[0]))
    with zipfile.ZipFile(inner) as archive, archive.open("TaxaSwap.txt") as lines:
        return parse_lines(lines)


def discount_factors(points: pl.DataFrame, curve: pl.DataFrame) -> pl.DataFrame:
    """Acrescenta `discount` a uma tabela com `date` e `business_days`.

    Entre dois vértices, a taxa a termo é constante (flat forward): ln(1/D) é linear em
    dias úteis. Prazos além do último vértice ficam nulos, em vez de extrapolados.
    """
    missing = sorted(set(points["date"]) - set(curve["date"]))
    if missing:
        raise RatesError(f"sem curva para {len(missing)} dias, o primeiro é {missing[0]}")

    wanted = points.select("date", "business_days").unique()
    parts = [wanted.clear().with_columns(pl.lit(None, pl.Float64).alias("discount"))]
    vertices = curve.partition_by("date", as_dict=True)
    for key, group in wanted.partition_by("date", as_dict=True).items():
        days = vertices[key]["business_days"].to_numpy()
        growth = np.log1p(vertices[key]["rate"].to_numpy()) * days / BUSINESS_DAYS_PER_YEAR
        log_growth = np.interp(
            group["business_days"].to_numpy(), np.r_[0, days], np.r_[0.0, growth], right=np.nan
        )
        parts.append(group.with_columns(pl.Series("discount", np.exp(-log_growth)).fill_nan(None)))
    return points.join(pl.concat(parts), on=["date", "business_days"], how="left")


def load_curve(processed_dir: Path) -> pl.DataFrame:
    paths = sorted((processed_dir / "rates").glob("*.parquet"))
    if not paths:
        raise FileNotFoundError("sem curva de juros; rode `volb3 rates` antes")
    return pl.concat([pl.read_parquet(path) for path in paths])
