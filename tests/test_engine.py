import math

import mpmath
import numpy as np
import pytest

from volb3 import _engine

F, T, D = 165.0, 0.25, 0.97


def solve(price, forward=F, strike=F, years=T, discount=D, call=True):
    columns = ([v] for v in (price, forward, strike, years, discount, call))
    vols, codes = _engine.implied_vols(*columns)
    return vols[0], _engine.STATUS[codes[0]]


def reference_price(f, k, vol, t, d, call):
    """Black-76 com 50 dígitos, escrita direto da fórmula, sem a normalização do C++."""
    with mpmath.workdps(50):
        f, k, vol, t, d = map(mpmath.mpf, (f, k, vol, t, d))
        s = vol * mpmath.sqrt(t)
        d1 = mpmath.log(f / k) / s + s / 2
        sign = 1 if call else -1
        return float(sign * d * (f * mpmath.ncdf(sign * d1) - k * mpmath.ncdf(sign * (d1 - s))))


def test_known_black_scholes_value():
    forward, discount = 100 * math.exp(0.05), math.exp(-0.05)
    assert _engine.black76(forward, 100, 0.2, 1, discount, True) == pytest.approx(
        10.450583572185565, abs=1e-12
    )


@pytest.mark.parametrize("call", [True, False])
@pytest.mark.parametrize("vol", [0.05, 0.2, 0.8, 3.0])
@pytest.mark.parametrize("ratio", [0.5, 0.8, 1.0, 1.001, 1.25, 2.0])
@pytest.mark.parametrize("years", [1 / 365, 0.25, 2.0])
def test_against_high_precision(call, vol, ratio, years):
    strike = F * ratio
    expected = reference_price(F, strike, vol, years, D, call)
    # Em preços como 1e-170, as duas parcelas da fórmula quase se cancelam e restam
    # cerca de 10 algarismos. É irrelevante na prática, mas não é erro zero.
    tolerance = 1e-10 if expected > 1e-100 else 1e-9
    assert _engine.black76(F, strike, vol, years, D, call) == pytest.approx(
        expected, rel=tolerance, abs=1e-300
    )
    is_otm = (strike >= F) if call else (strike <= F)
    if is_otm and expected > 1e-250:
        solved, status = solve(expected, strike=strike, years=years, call=call)
        assert status == "ok"
        assert solved == pytest.approx(vol, rel=1e-9)
    elif expected > 0:
        # ITM: a volatilidade pode ser irrecuperável, mas uma resposta tem de reproduzir o preço.
        solved, status = solve(expected, strike=strike, years=years, call=call)
        assert status in ("ok", "below_intrinsic")
        if status == "ok":
            again = _engine.black76(F, strike, solved, years, D, call)
            assert again == pytest.approx(expected, rel=1e-12)


@pytest.mark.parametrize(
    ("kwargs", "status"),
    [
        ({"price": D * 15 - 0.01, "strike": 150}, "below_intrinsic"),
        ({"price": D * 15, "strike": 150}, "below_intrinsic"),
        ({"price": D * F + 0.01}, "above_maximum"),
        ({"price": 0.0}, "invalid_input"),
        ({"price": math.nan}, "invalid_input"),
        ({"price": math.inf}, "invalid_input"),
        ({"price": 1.0, "years": 0.0}, "invalid_input"),
    ],
)
def test_prices_without_solution(kwargs, status):
    vol, got = solve(**kwargs)
    assert got == status
    assert math.isnan(vol)


def test_exact_root_is_not_replaced_by_bisection():
    # Regressão: ao acertar a raiz em cheio, o passo seguinte caía na ponta do
    # intervalo, e a bisseção devolvia um ponto a cerca de 7e-10 da resposta.
    price = _engine.black76(F, 2 * F, 0.8, 0.25, D, False)
    assert solve(price, strike=2 * F, call=False)[0] == pytest.approx(0.8, rel=1e-13)


def test_bad_row_does_not_affect_others():
    prices = np.array([5.0, math.nan, 5.0])
    ones = np.ones(3)
    vols, codes = _engine.implied_vols(prices, F * ones, F * ones, T * ones, ones, ones == 1)
    assert codes.tolist() == [0, 1, 0]
    assert vols[0] == vols[2]


def test_columns_must_have_same_length():
    with pytest.raises(ValueError):
        _engine.implied_vols([1.0, 2.0], [F], [F], [T], [D], [True])
