"""Linha de comando: `volb3 import`, `rates`, `summary`, `smile` e `dashboard`."""

import argparse
import subprocess
import sys
from datetime import date
from importlib.resources import files
from pathlib import Path

import polars as pl

from volb3.chain import load_chain
from volb3.cotahist import read_zip
from volb3.download import fetch_rates, fetch_year
from volb3.rates import load_curve
from volb3.rates import read_zip as read_rates
from volb3.smile import smile


def import_years(args: argparse.Namespace) -> None:
    for year in args.years:
        archive = fetch_year(year, args.data / "raw", args.refresh)
        quotes = read_zip(archive, args.ticker)
        target = args.data / "processed" / args.ticker / f"{year}.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        quotes.write_parquet(target)
        print(f"{year}: {quotes['date'].n_unique()} pregões, {quotes.height} linhas -> {target}")


def import_rates(args: argparse.Namespace) -> None:
    processed = args.data / "processed"
    for year in args.years:
        quotes = pl.read_parquet(processed / args.ticker / f"{year}.parquet", columns=["date"])
        days = quotes["date"].unique().sort().to_list()
        curves = []
        for day in days:
            archive = fetch_rates(day, args.data / "raw")
            curve = read_rates(archive)
            if curve["date"].unique().to_list() != [day]:
                raise SystemExit(f"{archive} não contém a curva de {day}")
            curves.append(curve)
        target = processed / "rates" / f"{year}.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        pl.concat(curves).write_parquet(target)
        print(f"{year}: {len(days)} curvas -> {target}")


def summary(args: argparse.Namespace) -> None:
    chain = load_chain(args.data / "processed", args.ticker)
    by_year = (
        chain.group_by(pl.col("date").dt.year().alias("ano"))
        .agg(
            pl.col("date").n_unique().alias("pregoes"),
            pl.len().alias("opcoes"),
            pl.col("european").mean().round(3).alias("frac_europeias"),
            pl.col("is_traded").mean().round(3).alias("frac_10_negocios"),
            pl.col("has_quote").mean().round(3).alias("frac_bid_ask"),
        )
        .sort("ano")
    )
    print(by_year)


def show_smile(args: argparse.Namespace) -> None:
    chain = load_chain(args.data / "processed", args.ticker)
    result = smile(chain.filter(pl.col("date") == args.date), load_curve(args.data / "processed"))
    if result.is_empty():
        raise SystemExit(f"sem cotações suficientes de {args.ticker} em {args.date}")
    columns = ["ticker", "kind", "strike", "mid", "iv_bid", "iv", "iv_ask", "iv_status"]
    for (expiry,), group in result.group_by("expiry", maintain_order=True):
        first = group.row(0, named=True)
        print(
            f"\n{expiry} ({first['business_days']} dias úteis) termo={first['forward']:.2f} "
            f"pares={first['pairs']} compatíveis={first['pairs_consistent']:.0%}"
        )
        with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_hide_dataframe_shape=True, float_precision=4):
            print(group.select(columns))


def dashboard(args: argparse.Namespace) -> None:
    script = str(files("volb3").joinpath("dashboard.py"))
    options = ["--server.address=localhost", "--browser.gatherUsageStats=false"]
    options += ["--server.showEmailPrompt=false", "--client.toolbarMode=minimal"]
    command = [sys.executable, "-m", "streamlit", "run", script, *options]
    command += ["--", str(args.data / "processed")]
    try:
        code = subprocess.run(command, check=False).returncode
    except KeyboardInterrupt:
        return
    raise SystemExit(code)


def main() -> None:
    parser = argparse.ArgumentParser(prog="volb3")
    parser.add_argument("--data", type=Path, default=Path("data"), help="pasta de dados")
    commands = parser.add_subparsers(required=True)

    importer = commands.add_parser("import", help="baixa e processa anos do COTAHIST")
    importer.add_argument("years", type=int, nargs="+")
    importer.add_argument("--ticker", default="BOVA11")
    importer.add_argument("--refresh", action="store_true", help="baixa de novo")
    importer.set_defaults(run=import_years)

    rater = commands.add_parser("rates", help="baixa a curva DI x pré de cada pregão importado")
    rater.add_argument("years", type=int, nargs="+")
    rater.add_argument("--ticker", default="BOVA11", help="ativo cujos pregões serão usados")
    rater.set_defaults(run=import_rates)

    summarizer = commands.add_parser("summary", help="resume a cadeia de opções")
    summarizer.add_argument("--ticker", default="BOVA11")
    summarizer.set_defaults(run=summary)

    smiler = commands.add_parser("smile", help="volatilidade implícita de um pregão")
    smiler.add_argument("date", type=date.fromisoformat, help="AAAA-MM-DD")
    smiler.add_argument("--ticker", default="BOVA11")
    smiler.set_defaults(run=show_smile)

    viewer = commands.add_parser("dashboard", help="abre o painel no navegador")
    viewer.set_defaults(run=dashboard)

    args = parser.parse_args()
    args.run(args)
