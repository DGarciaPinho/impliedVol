"""Painel em Streamlit. Só apresenta: todo cálculo fica em `volb3.smile`."""

import sys
from datetime import date
from pathlib import Path

import plotly.graph_objects as go
import polars as pl
import streamlit as st

from volb3.chain import load_chain
from volb3.rates import load_curve
from volb3.smile import atm_vols, smile

TICKER = "BOVA11"
TARGET_DAYS = 21  # cerca de um mês
MIN_DAYS = 5  # na última semana, a volatilidade no dinheiro fica instável

# Uma cor por vencimento, do mais curto ao mais longo; distinguíveis por daltônicos.
COLORS = {
    "light": ["#257de0", "#f47230", "#00b894"],
    "dark": ["#338ced", "#e76624", "#00a888"],
}
SYMBOLS = ["circle", "diamond", "square"]


def br(value: float, decimals: int = 2) -> str:
    return f"{value:,.{decimals}f}".translate(str.maketrans(",.", ".,"))


def percent(value: float | None) -> str:
    return "—" if value is None else f"{br(100 * value, 1)}%"


@st.cache_data(show_spinner="Calculando as volatilidades…")
def load(processed: Path, version: tuple[float, ...]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """`version` são as datas dos arquivos: um novo download invalida o cache."""
    options = smile(load_chain(processed, TICKER), load_curve(processed))
    return options, atm_vols(options)


def base_layout(figure: go.Figure, height: int, x_title: str) -> None:
    figure.update_layout(
        height=height,
        margin={"l": 0, "r": 0, "t": 30, "b": 0},
        separators=",.",
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0},
        xaxis={"title": x_title, "showgrid": False},
        yaxis={"title": "Volatilidade implícita (% a.a.)", "ticksuffix": "%"},
    )


def smile_figure(options: pl.DataFrame, by_strike: bool, colors: list[str]) -> go.Figure:
    figure = go.Figure()
    groups = options.partition_by("expiry", maintain_order=True)
    # O número de vencimentos por dia é pequeno; se passar de três, ficam os mais curtos.
    for group, color, symbol in zip(groups, colors, SYMBOLS, strict=False):
        first = group.row(0, named=True)
        x = group["strike"] if by_strike else 100 * (group["strike"] / group["forward"] - 1)
        figure.add_scatter(
            x=x,
            y=100 * group["iv"],
            error_y={
                "array": 100 * (group["iv_ask"] - group["iv"]),
                "arrayminus": 100 * (group["iv"] - group["iv_bid"]),
                "thickness": 1,
                "width": 0,
            },
            customdata=group.select(
                "ticker", "strike", "bid", "ask", pl.col("iv_bid", "iv_ask") * 100
            ).rows(),
            mode="markers",
            marker={"color": color, "symbol": symbol, "size": 8},
            name=f"{first['expiry']:%d/%m/%Y} ({first['business_days']} dias úteis)",
            showlegend=True,
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>Strike %{customdata[1]:.2f}"
                "<br>Volatilidade %{y:.1f}% (%{customdata[4]:.1f}% a %{customdata[5]:.1f}%)"
                "<br>Bid %{customdata[2]:.2f}, ask %{customdata[3]:.2f}<extra></extra>"
            ),
        )
    base_layout(figure, 430, "Strike (R$)" if by_strike else "Distância do strike ao termo (%)")
    return figure


def history_figure(points: pl.DataFrame, day: date, color: str) -> go.Figure:
    figure = go.Figure()
    figure.add_scatter(
        x=points["date"],
        y=100 * points["atm_iv"],
        customdata=points.select(
            pl.col("expiry").dt.strftime("%d/%m/%Y"), pl.col("business_days")
        ).rows(),
        mode="markers",
        marker={"color": color, "size": 8, "opacity": 0.75},
        hovertemplate=(
            "<b>%{x|%d/%m/%Y}</b><br>Volatilidade %{y:.1f}%"
            "<br>Vencimento %{customdata[0]} (%{customdata[1]} dias úteis)<extra></extra>"
        ),
    )
    figure.add_vline(x=day.isoformat(), line_width=1, line_color="#888888")
    base_layout(figure, 320, "")
    figure.update_xaxes(tickformat="%m/%Y")
    figure.update_yaxes(rangemode="tozero")
    return figure


def main(processed: Path) -> None:
    st.set_page_config(page_title="Volatilidade BOVA11", layout="wide")
    st.title("Volatilidade implícita do BOVA11")

    files = sorted([*(processed / TICKER).glob("*.parquet"), *(processed / "rates").glob("*")])
    try:
        options, atm = load(processed, tuple(f.stat().st_mtime for f in files))
    except FileNotFoundError as error:
        st.error(f"Dados não encontrados: {error}")
        return
    if options.is_empty():
        st.error("Nenhum pregão importado tem liquidez para calcular o sorriso.")
        return

    colors = COLORS["dark" if st.context.theme.type == "dark" else "light"]
    day_column, axis_column = st.columns(2)
    days = options["date"].unique().sort(descending=True).to_list()
    day = day_column.selectbox(
        "Pregão",
        days,
        format_func=lambda d: f"{d:%d/%m/%Y}",
        help="Só aparecem os pregões com liquidez suficiente.",
    )
    axis = axis_column.radio("Eixo horizontal", ["Strike", "Distância do termo"], horizontal=True)

    today = options.filter(pl.col("date") == day)
    expiries = atm.filter(pl.col("date") == day)
    columns = st.columns(1 + len(COLORS["light"]))
    columns[0].metric("Fechamento do BOVA11", f"R$ {br(today['spot'][0])}")
    for column, row in zip(columns[1:], expiries.iter_rows(named=True), strict=False):
        column.metric(f"No dinheiro, vence {row['expiry']:%d/%m/%Y}", percent(row["atm_iv"]))

    st.subheader("Sorriso de volatilidade")
    st.plotly_chart(smile_figure(today, axis == "Strike", colors), key="smile")
    st.caption(
        "Cada ponto é uma opção fora do dinheiro: puts abaixo do termo, calls acima. "
        "A barra vertical vai da volatilidade do bid à do ask."
    )
    st.dataframe(
        expiries.select(
            pl.col("expiry").alias("Vencimento"),
            pl.col("business_days").alias("Dias úteis"),
            pl.col("forward").round(2).alias("Termo (R$)"),
            (100 * pl.col("rate")).round(2).alias("Juro DI (% a.a.)"),
            (100 * pl.col("atm_iv")).round(1).alias("Vol. no dinheiro (%)"),
            pl.col("options").alias("Opções"),
            pl.col("pairs").alias("Pares call-put"),
            (100 * pl.col("pairs_consistent")).round(0).alias("Pares compatíveis (%)"),
        ),
        hide_index=True,
        column_config={
            "Vencimento": st.column_config.DateColumn(format="DD/MM/YYYY"),
            "Termo (R$)": st.column_config.NumberColumn(format="localized"),
            "Juro DI (% a.a.)": st.column_config.NumberColumn(format="localized"),
            "Vol. no dinheiro (%)": st.column_config.NumberColumn(format="localized"),
            "Pares compatíveis (%)": st.column_config.NumberColumn(
                format="localized",
                help="Pares cujo termo concorda com a mediana, dentro do spread.",
            ),
        },
    )
    with st.expander("Ver as opções do dia"):
        st.dataframe(
            today.select(
                pl.col("expiry").alias("Vencimento"),
                pl.col("ticker").alias("Opção"),
                pl.col("kind").alias("Tipo"),
                pl.col("strike").alias("Strike"),
                pl.col("bid").alias("Bid"),
                pl.col("ask").alias("Ask"),
                pl.col("trades").alias("Negócios"),
                (100 * pl.col("iv_bid")).round(1).alias("Vol. bid (%)"),
                (100 * pl.col("iv")).round(1).alias("Vol. (%)"),
                (100 * pl.col("iv_ask")).round(1).alias("Vol. ask (%)"),
            ),
            hide_index=True,
            column_config={
                "Vencimento": st.column_config.DateColumn(format="DD/MM/YYYY"),
                **{
                    name: st.column_config.NumberColumn(format="localized")
                    for name in ("Strike", "Bid", "Ask", "Vol. bid (%)", "Vol. (%)", "Vol. ask (%)")
                },
            },
        )

    st.subheader("Histórico da volatilidade no dinheiro")
    history = (
        atm.filter(pl.col("business_days") >= MIN_DAYS)
        .drop_nulls("atm_iv")
        .sort("date", (pl.col("business_days") - TARGET_DAYS).abs())
        .unique("date", keep="first", maintain_order=True)
    )
    st.plotly_chart(history_figure(history, day, colors[0]), key="history")
    st.caption(
        f"Um ponto por pregão, no vencimento mais próximo de {TARGET_DAYS} dias úteis (mínimo de "
        f"{MIN_DAYS}). O prazo varia de um ponto para outro, e os vazios são dias sem liquidez "
        "suficiente. A linha vertical marca o pregão escolhido."
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/processed"))
