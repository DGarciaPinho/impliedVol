"""Da cadeia de opções ao sorriso: filtro de spread, termo por paridade e volatilidade."""

import polars as pl

from volb3 import _engine
from volb3.calendar import BUSINESS_DAYS_PER_YEAR, business_days
from volb3.rates import discount_factors

# Para o termo, importa o erro em reais frente ao nível do ativo.
MAX_FORWARD_ERROR = 0.0025
MIN_PAIRS = 3
# Para a volatilidade, importa o spread relativo ao preço da opção. O piso em reais
# evita eliminar opções baratas, em que poucos centavos já são um spread grande.
MAX_RELATIVE_SPREAD = 0.20
MIN_SPREAD_ALLOWANCE = 0.10

GROUP = ["date", "expiry"]


def usable_quotes(chain: pl.DataFrame, curve: pl.DataFrame) -> pl.DataFrame:
    """Opções europeias vivas, negociadas e com oferta nos dois lados, já com desconto."""
    quotes = chain.filter("european", "has_quote", "is_traded", pl.col("expiry") > pl.col("date"))
    days = business_days(quotes["date"].to_numpy(), quotes["expiry"].to_numpy())
    quotes = quotes.with_columns(pl.Series("business_days", days, dtype=pl.Int64)).with_columns(
        (pl.col("business_days") / BUSINESS_DAYS_PER_YEAR).alias("years")
    )
    return discount_factors(quotes, curve).drop_nulls("discount")


def implied_forwards(quotes: pl.DataFrame) -> pl.DataFrame:
    """Termo de cada dia e vencimento pela paridade: F = K + (C - P) / D."""
    columns = [*GROUP, "strike", "bid", "ask", "mid"]
    calls = quotes.filter(pl.col("kind") == "call").select(*columns, "discount")
    puts = quotes.filter(pl.col("kind") == "put").select(columns)
    spreads = pl.col("ask") - pl.col("bid") + pl.col("ask_put") - pl.col("bid_put")
    pairs = (
        calls.join(puts, on=[*GROUP, "strike"], suffix="_put")
        .with_columns(
            (pl.col("strike") + (pl.col("mid") - pl.col("mid_put")) / pl.col("discount")).alias(
                "candidate"
            ),
            (spreads / 2 / pl.col("discount")).alias("error"),
        )
        .filter(pl.col("error") <= MAX_FORWARD_ERROR * pl.col("strike"))
    )
    # Mediana: um par com cotação velha não arrasta o resultado, como faria na média.
    forward = pl.col("candidate").median()
    return (
        pairs.group_by(GROUP)
        .agg(
            forward.alias("forward"),
            pl.len().alias("pairs"),
            ((pl.col("candidate") - forward).abs() <= pl.col("error"))
            .mean()
            .alias("pairs_consistent"),
        )
        .filter(pl.col("pairs") >= MIN_PAIRS)
        .sort(GROUP)
    )


def _vols(options: pl.DataFrame, price: str) -> tuple[pl.Series, pl.Series]:
    vols, codes = _engine.implied_vols(
        *(options[c].to_numpy() for c in (price, "forward", "strike", "years", "discount")),
        (options["kind"] == "call").to_numpy(),
    )
    status = pl.Series([_engine.STATUS[code] for code in codes], dtype=pl.String)
    return pl.Series(vols).fill_nan(None), status


def smile(chain: pl.DataFrame, curve: pl.DataFrame) -> pl.DataFrame:
    """Volatilidade implícita das opções OTM, em base 252."""
    quotes = usable_quotes(chain, curve)
    otm = pl.when(pl.col("kind") == "call").then(pl.col("strike") >= pl.col("forward"))
    allowance = pl.max_horizontal(pl.lit(MIN_SPREAD_ALLOWANCE), MAX_RELATIVE_SPREAD * pl.col("mid"))
    options = (
        quotes.join(implied_forwards(quotes), on=GROUP)
        .filter(otm.otherwise(pl.col("strike") < pl.col("forward")))
        # A folga absorve o arredondamento binário: 0.13 - 0.03 é maior que 0.10.
        .filter(pl.col("ask") - pl.col("bid") <= allowance + 1e-9)
    )
    iv, status = _vols(options, "mid")
    return options.with_columns(
        (pl.col("strike") / pl.col("forward")).log().alias("log_moneyness"),
        iv.alias("iv"),
        _vols(options, "bid")[0].alias("iv_bid"),
        _vols(options, "ask")[0].alias("iv_ask"),
        status.alias("iv_status"),
    ).with_columns((pl.col("iv") ** 2 * pl.col("years")).alias("total_variance"))


def atm_vols(options: pl.DataFrame) -> pl.DataFrame:
    """Resumo de cada sorriso, com a volatilidade no dinheiro (strike igual ao termo).

    Interpola a variância total em log-moneyness entre as duas opções vizinhas. Se só há
    opções de um lado do termo, fica nula: não extrapolamos.
    """
    k, w = pl.col("log_moneyness"), pl.col("total_variance")
    # Abaixo do termo só há puts, e acima só calls: os vizinhos são o último e o primeiro.
    k_put, w_put = (c.filter(k < 0).last() for c in (k, w))
    k_call, w_call = (c.filter(k >= 0).first() for c in (k, w))
    atm_variance = w_put + (w_call - w_put) * -k_put / (k_call - k_put)
    return (
        options.drop_nulls("total_variance")
        .sort(*GROUP, "log_moneyness")
        .group_by(GROUP, maintain_order=True)
        .agg(
            pl.col("business_days", "forward", "pairs", "pairs_consistent").first(),
            (pl.col("discount") ** (-1 / pl.col("years")) - 1).first().alias("rate"),
            pl.len().alias("options"),
            (atm_variance / pl.col("years").first()).sqrt().alias("atm_iv"),
        )
    )
