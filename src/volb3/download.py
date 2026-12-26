"""Download dos arquivos anuais da B3, com cache local."""

import shutil
import urllib.request
from pathlib import Path

BASE_URL = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist"


def fetch_year(year: int, raw_dir: Path, refresh: bool = False) -> Path:
    """Baixa o ano, se ainda não estiver em disco. O ano corrente muda todo pregão."""
    target = raw_dir / f"COTAHIST_A{year}.ZIP"
    if target.exists() and not refresh:
        return target
    raw_dir.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    with (
        urllib.request.urlopen(f"{BASE_URL}/{target.name}", timeout=60) as response,
        partial.open("wb") as output,
    ):
        shutil.copyfileobj(response, output)
    # Só troca o nome no fim: um download interrompido nunca passa por completo.
    partial.replace(target)
    return target
