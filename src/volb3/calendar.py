"""Dias úteis bancários, a base da convenção brasileira de 252 dias.

Não é o calendário de pregões: 24/12 e 31/12 podem não ter pregão, mas contam como dia
útil na taxa DI.
"""

from datetime import date, timedelta
from functools import cache

import numpy as np

BUSINESS_DAYS_PER_YEAR = 252
FIXED = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 25)]
# Dias em relação à Páscoa: segunda e terça de Carnaval, Sexta-feira Santa, Corpus Christi.
FROM_EASTER = [-48, -47, -2, 60]


def easter(year: int) -> date:
    """Páscoa gregoriana, pelo algoritmo de Meeus/Jones/Butcher."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


@cache
def holidays(year: int) -> tuple[date, ...]:
    days = [date(year, month, day) for month, day in FIXED]
    days += [easter(year) + timedelta(days=offset) for offset in FROM_EASTER]
    if year >= 2024:  # Consciência Negra: feriado nacional desde a Lei 14.759/2023
        days.append(date(year, 11, 20))
    return tuple(sorted(days))


def business_days(start: np.ndarray, end: np.ndarray) -> np.ndarray:
    """Dias úteis entre duas colunas de datas, contando a inicial e não a final."""
    start, end = np.asarray(start, "datetime64[D]"), np.asarray(end, "datetime64[D]")
    if start.size == 0:
        return np.zeros(0, dtype=np.int64)
    years = range(start.min().item().year, end.max().item().year + 1)
    closed = np.array([day for year in years for day in holidays(year)], "datetime64[D]")
    return np.busday_count(start, end, holidays=closed)
