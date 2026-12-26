"""Download dos arquivos públicos da B3, com cache local."""

import shutil
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

QUOTES_URL = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist"
RATES_URL = "https://www.b3.com.br/pesquisapregao/download?filelist="
RATES_PAUSE = 0.5  # segundos entre downloads: com conexões paralelas, a B3 responde 429
MAX_ATTEMPTS = 6


def _open(url: str):
    """Abre a URL; se o servidor pedir para esperar (429 ou 503), espera e tenta de novo."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return urllib.request.urlopen(url, timeout=60)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 503) or attempt == MAX_ATTEMPTS:
                raise
            wait = error.headers.get("Retry-After", "")
            time.sleep(int(wait) if wait.isdigit() else 5 * 2**attempt)


def _fetch(url: str, target: Path, refresh: bool) -> Path:
    if target.exists() and not refresh:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    with (
        _open(url) as response,
        partial.open("wb") as output,
    ):
        shutil.copyfileobj(response, output)
    # O site pode responder 200 com uma página de erro.
    if not zipfile.is_zipfile(partial):
        partial.unlink()
        raise OSError(f"a B3 não devolveu um zip em {url}")
    # Só troca o nome no fim: um download interrompido nunca passa por completo.
    partial.replace(target)
    return target


def fetch_year(year: int, raw_dir: Path, refresh: bool = False) -> Path:
    """Cotações de um ano. O ano corrente muda a cada pregão."""
    name = f"COTAHIST_A{year}.ZIP"
    return _fetch(f"{QUOTES_URL}/{name}", raw_dir / name, refresh)


def fetch_rates(day: date, raw_dir: Path) -> Path:
    """Taxas de mercado para swaps de um pregão. Não mudam depois de publicadas."""
    name = f"TS{day:%y%m%d}"
    target = raw_dir / "rates" / f"{name}.zip"
    if not target.exists():
        time.sleep(RATES_PAUSE)
    return _fetch(f"{RATES_URL}{name}.ex_", target, refresh=False)
