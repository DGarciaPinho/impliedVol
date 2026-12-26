#pragma once

#include "black76.hpp"

#include <cmath>
#include <limits>

namespace volb3 {

enum class IvStatus {
    Ok,
    InvalidInput,
    BelowIntrinsic,  // preço sem valor temporal: viola o limite inferior ou encosta nele
    AboveMaximum,    // preço viola o limite superior
    NotConverged,
};

struct IvResult {
    double vol;  // NaN quando status != Ok
    IvStatus status;
};

// Volatilidade implícita de uma opção europeia, por Newton protegido por bisseção.
inline IvResult impliedVol(double price, double forward, double strike, double years,
                           double discount, bool isCall) {
    constexpr double nan = std::numeric_limits<double>::quiet_NaN();
    constexpr double eps = std::numeric_limits<double>::epsilon();

    // A comparação com > também rejeita NaN; isfinite rejeita infinito.
    const auto positive = [](double value) { return value > 0.0 && std::isfinite(value); };
    if (!positive(price) || !positive(forward) || !positive(strike) || !positive(years) ||
        !positive(discount)) {
        return {nan, IvStatus::InvalidInput};
    }

    // 1. Só o valor temporal depende da volatilidade. Descontá-lo do intrínseco
    //    transforma uma opção ITM na OTM equivalente (paridade put-call).
    const double undiscounted = price / discount;
    const double timeValue = undiscounted - intrinsic(forward, strike, isCall);
    // Abaixo disso, o valor temporal é só ruído de arredondamento da subtração.
    if (timeValue <= 8.0 * eps * undiscounted) return {nan, IvStatus::BelowIntrinsic};
    if (timeValue >= std::min(forward, strike)) return {nan, IvStatus::AboveMaximum};

    // 2. Normaliza: sobra uma equação com uma incógnita, v = sigma * sqrt(T).
    const double x = -std::abs(std::log(forward / strike));
    const double target = timeValue / std::sqrt(forward * strike);
    const double logTarget = std::log(target);

    // 3. Intervalo que contém a raiz: o preço é crescente em v.
    double low = 0.0;
    double high = 1.0;
    while (otmPrice(x, high) < target) {
        low = high;
        high *= 2.0;
        if (high > 64.0) return {nan, IvStatus::NotConverged};
    }

    // 4. Chute: ponto de inflexão do preço, ou a aproximação ATM quando x ~ 0.
    double v = std::max(std::sqrt(-2.0 * x), target * std::sqrt(2.0 * std::numbers::pi));
    if (!(v > low && v < high)) v = 0.5 * (low + high);

    // 5. Newton em ln(preço), que é bem mais próximo de uma reta na cauda.
    constexpr double tolerance = 1e-13;
    for (int i = 0; i < 100; ++i) {
        const double model = otmPrice(x, v);
        (model < target ? low : high) = v;

        double next = v - (std::log(model) - logTarget) * model / otmVega(x, v);
        // A convergência vem antes do teste do intervalo: na raiz exata, next == v,
        // que agora é uma das pontas, e a bisseção jogaria fora a resposta certa.
        const bool converged = std::abs(next - v) <= tolerance * v;
        if (converged || high - low <= tolerance * v) return {v / std::sqrt(years), IvStatus::Ok};

        // Escrito em negativa para que um passo NaN também caia na bisseção.
        if (!(next > low && next < high)) next = 0.5 * (low + high);
        v = next;
    }
    return {nan, IvStatus::NotConverged};
}

}  // namespace volb3
