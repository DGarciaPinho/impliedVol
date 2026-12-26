#pragma once

#include <algorithm>
#include <cmath>
#include <numbers>

namespace volb3 {

// erfc, e não 1 + erf: na cauda, 1 + erf(-x) subtrai números quase iguais e
// perde todos os algarismos significativos.
inline double normCdf(double x) {
    return 0.5 * std::erfc(-x / std::numbers::sqrt2);
}

inline double normPdf(double x) {
    return std::exp(-0.5 * x * x) / std::sqrt(2.0 * std::numbers::pi);
}

// Preço normalizado de uma opção fora do dinheiro: preço / (D * sqrt(F K)).
//   x = -|ln(F/K)| <= 0      v = sigma * sqrt(T) > 0
// Por simetria, vale para a call OTM e para a put OTM.
inline double otmPrice(double x, double v) {
    const double d1 = x / v + 0.5 * v;
    return std::exp(0.5 * x) * normCdf(d1) - std::exp(-0.5 * x) * normCdf(d1 - v);
}

// Derivada de otmPrice em relação a v.
inline double otmVega(double x, double v) {
    return std::exp(0.5 * x) * normPdf(x / v + 0.5 * v);
}

inline double intrinsic(double forward, double strike, bool isCall) {
    return std::max(isCall ? forward - strike : strike - forward, 0.0);
}

// Preço de Black-76. A parte ITM entra pela paridade: ITM = intrínseco + OTM.
inline double black76(double forward, double strike, double vol, double years, double discount,
                      bool isCall) {
    const double x = -std::abs(std::log(forward / strike));
    const double timeValue = std::sqrt(forward * strike) * otmPrice(x, vol * std::sqrt(years));
    return discount * (intrinsic(forward, strike, isCall) + timeValue);
}

}  // namespace volb3
