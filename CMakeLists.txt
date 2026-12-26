cmake_minimum_required(VERSION 3.20)
project(volb3 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(pybind11 CONFIG REQUIRED)

# Sem -ffast-math: ele permite ao compilador ignorar NaN e infinito, que o motor trata.
pybind11_add_module(_engine cpp/bindings.cpp)
target_compile_options(_engine PRIVATE -Wall -Wextra -Wpedantic)
install(TARGETS _engine DESTINATION volb3)
