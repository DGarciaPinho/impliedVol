"""Leitura do COTAHIST, o arquivo público de cotações históricas da B3.

Cada linha tem 245 caracteres, com campos em posições fixas. O arquivo anual tem
milhões de linhas, então filtramos pelo ticker antes de interpretar os campos.
"""

import zipfile
from collections.abc import Iterable, Iterator
from datetime import date
from pathlib import Path

import polars as pl

RECORD_LENGTH = 245
SPOT, CALL, PUT = "010", "070", "080"

SCHEMA = {
    "date": pl.Date,
    "ticker": pl.String,
    "market": pl.String,
    "isin": pl.String,
    "european": pl.Boolean,
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "average": pl.Float64,
    "last": pl.Float64,
    "bid": pl.Float64,
    "ask": pl.Float64,
    "trades": pl.Int64,
    "quantity": pl.Int64,
    "volume": pl.Float64,
    "strike": pl.Float64,
    "expiry": pl.Date,
}


class CotahistError(ValueError):
    """O arquivo não segue o formato esperado."""


def _date(text: str) -> date:
    return date(int(text[:4]), int(text[4:6]), int(text[6:8]))


def _cents(text: str) -> float:
    return int(text) / 100


def _decode(raw: bytes) -> str:
    # Um caractere acentuado em UTF-8 ocupa 2 bytes e deslocaria os campos se a
    # linha fosse fatiada em bytes. Isso acontece de verdade no arquivo de 2026.
    try:
        line = raw.decode("utf-8")
    except UnicodeDecodeError:
        line = raw.decode("latin-1")
    line = line.rstrip("\r\n")
    if len(line) != RECORD_LENGTH:
        raise CotahistError(f"linha com {len(line)} caracteres, esperados {RECORD_LENGTH}")
    return line


def parse_record(raw: bytes) -> dict:
    """Interpreta uma linha de cotação (tipo 01)."""
    line = _decode(raw)
    market = line[24:27]
    is_option = market in (CALL, PUT)
    if line[210:217] != "0000001":
        # Outro fator significa preço por lote; aceitar em silêncio daria preço errado.
        raise CotahistError(f"fator de cotação não suportado: {line[210:217]}")
    return {
        "date": _date(line[2:10]),
        "ticker": line[12:24].strip(),
        "market": market,
        "isin": line[230:242],
        # A B3 acrescenta "E" ao nome resumido das opções europeias (BOVA -> BOVAE).
        "european": line[27:39].split()[0].endswith("E") if is_option else None,
        "open": _cents(line[56:69]),
        "high": _cents(line[69:82]),
        "low": _cents(line[82:95]),
        "average": _cents(line[95:108]),
        "last": _cents(line[108:121]),
        "bid": _cents(line[121:134]) or None,  # zero no arquivo = sem oferta
        "ask": _cents(line[134:147]) or None,
        "trades": int(line[147:152]),
        "quantity": int(line[152:170]),
        "volume": _cents(line[170:188]),
        "strike": _cents(line[188:201]) if is_option else None,
        "expiry": _date(line[202:210]) if is_option else None,
    }


def _records(lines: Iterable[bytes], underlying: str) -> Iterator[dict]:
    spot_ticker = underlying.encode().ljust(12)
    root = underlying[:4].encode()
    header = trailer = None
    count = 0
    for raw in lines:
        count += 1
        kind = raw[:2]
        if kind == b"01":
            # O ticker vem antes de qualquer campo com acento: comparar bytes é seguro.
            market = raw[24:27]
            if (market == b"010" and raw[12:24] == spot_ticker) or (
                market in (b"070", b"080") and raw[12:16] == root
            ):
                yield parse_record(raw)
        elif kind == b"00":
            header = raw
        elif kind == b"99":
            trailer = raw
        else:
            raise CotahistError(f"tipo de registro desconhecido na linha {count}: {kind!r}")
    if header is None or trailer is None:
        raise CotahistError("arquivo truncado: falta o cabeçalho ou o rodapé")
    # O rodapé conta cabeçalho e rodapé no arquivo mensal, mas não no diário e no anual.
    expected = int(trailer[31:42])
    if expected not in (count, count - 2):
        raise CotahistError(f"rodapé informa {expected} registros, arquivo tem {count} linhas")


def parse_lines(lines: Iterable[bytes], underlying: str) -> pl.DataFrame:
    """Devolve o ativo e as suas opções.

    A raiz do ticker é ambígua (PETR3 e PETR4), então a associação final é pelo
    ISIN, que na opção é o do ativo-objeto.
    """
    df = pl.DataFrame(_records(lines, underlying), schema=SCHEMA)
    spot = df.filter(pl.col("market") == SPOT)
    if spot.is_empty():
        raise CotahistError(f"ativo {underlying} não encontrado no arquivo")
    df = df.join(spot.select("date", "isin").unique(), on=["date", "isin"], how="semi")
    if df.select("date", "ticker").is_duplicated().any():
        raise CotahistError("há mais de uma cotação para o mesmo ticker e dia")
    return df.sort("date", "market", "expiry", "strike", "ticker")


def read_zip(path: Path, underlying: str) -> pl.DataFrame:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != 1:
            raise CotahistError(f"esperado 1 arquivo no zip, encontrados {len(names)}")
        with archive.open(names[0]) as lines:
            return parse_lines(lines, underlying)
