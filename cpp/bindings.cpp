#include "implied_vol.hpp"

#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

#include <cstdint>
#include <stdexcept>

namespace py = pybind11;

// forcecast converte inteiros e listas; c_style garante memória contígua.
template <typename T>
using Array = py::array_t<T, py::array::c_style | py::array::forcecast>;

// Recebe colunas inteiras: atravessar a fronteira Python/C++ uma vez por opção
// custaria mais do que o próprio cálculo.
static py::tuple impliedVols(const Array<double>& price, const Array<double>& forward,
                             const Array<double>& strike, const Array<double>& years,
                             const Array<double>& discount, const Array<bool>& isCall) {
    const auto p = price.unchecked<1>();
    const auto f = forward.unchecked<1>();
    const auto k = strike.unchecked<1>();
    const auto t = years.unchecked<1>();
    const auto d = discount.unchecked<1>();
    const auto c = isCall.unchecked<1>();
    const py::ssize_t n = p.shape(0);
    if (f.shape(0) != n || k.shape(0) != n || t.shape(0) != n || d.shape(0) != n ||
        c.shape(0) != n) {
        throw std::invalid_argument("as colunas devem ter o mesmo tamanho");
    }

    py::array_t<double> vols(n);
    py::array_t<std::int8_t> statuses(n);
    auto vol = vols.mutable_unchecked<1>();
    auto status = statuses.mutable_unchecked<1>();
    for (py::ssize_t i = 0; i < n; ++i) {
        const auto result = volb3::impliedVol(p(i), f(i), k(i), t(i), d(i), c(i));
        vol(i) = result.vol;
        status(i) = static_cast<std::int8_t>(result.status);
    }
    return py::make_tuple(vols, statuses);
}

PYBIND11_MODULE(_engine, m) {
    // A ordem segue o enum IvStatus: o código devolvido é o índice nesta tupla.
    m.attr("STATUS") = py::make_tuple("ok", "invalid_input", "below_intrinsic", "above_maximum",
                                      "not_converged");
    m.def("implied_vols", &impliedVols, py::arg("price"), py::arg("forward"), py::arg("strike"),
          py::arg("years"), py::arg("discount"), py::arg("is_call"));
    m.def("black76", py::vectorize(volb3::black76), py::arg("forward"), py::arg("strike"),
          py::arg("vol"), py::arg("years"), py::arg("discount"), py::arg("is_call"));
}
