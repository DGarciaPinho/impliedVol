"""Consultas SQL sobre os dados processados."""

from importlib.resources import files
from pathlib import Path

import duckdb
import polars as pl


def load_chain(processed_dir: Path, underlying: str) -> pl.DataFrame:
    paths = sorted(str(p) for p in (processed_dir / underlying).glob("*.parquet"))
    if not paths:
        raise FileNotFoundError(f"sem dados de {underlying}; rode `volb3 import` antes")
    query = files("volb3").joinpath("sql/chain.sql").read_text(encoding="utf-8")
    with duckdb.connect() as db:
        db.read_parquet(paths).create_view("quotes")
        columns = db.execute(query)
        names = [column[0] for column in columns.description]
        return pl.DataFrame(
            columns.fetchall(), schema=names, orient="row", infer_schema_length=None
        )
