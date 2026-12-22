cmake_minimum_required(VERSION 3.20)
project(pegstress LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

set(PEGSTRESS_CORE_SOURCES
  core/src/arrivals.cpp
  core/src/waterfall.cpp
  core/src/engine.cpp
)

add_library(pegstress_core STATIC ${PEGSTRESS_CORE_SOURCES})
target_include_directories(pegstress_core PUBLIC core/include)
set_property(TARGET pegstress_core PROPERTY POSITION_INDEPENDENT_CODE ON)

# run_paths spreads paths across std::thread workers. Nothing else in the core
# is concurrent.
set(THREADS_PREFER_PTHREAD_FLAG ON)
find_package(Threads REQUIRED)
target_link_libraries(pegstress_core PUBLIC Threads::Threads)

# Sanitizers for the C++ tests, off by default. ASan and UBSan cannot both be
# asked for at once here because they are set on the same target.
option(PEGSTRESS_ASAN "Build with the address sanitizer" OFF)
option(PEGSTRESS_UBSAN "Build with the undefined behaviour sanitizer" OFF)
if(PEGSTRESS_ASAN)
  target_compile_options(pegstress_core PUBLIC -fsanitize=address -fno-omit-frame-pointer -g)
  target_link_options(pegstress_core PUBLIC -fsanitize=address)
endif()
if(PEGSTRESS_UBSAN)
  target_compile_options(pegstress_core PUBLIC -fsanitize=undefined -fno-omit-frame-pointer -g)
  target_link_options(pegstress_core PUBLIC -fsanitize=undefined)
endif()

find_package(pybind11 CONFIG REQUIRED)
pybind11_add_module(_core bindings/module.cpp)
target_link_libraries(_core PRIVATE pegstress_core)
install(TARGETS _core LIBRARY DESTINATION pegstress)

# C++ unit tests. Off by default so that a wheel build never needs the network.
option(PEGSTRESS_BUILD_TESTS "Build the C++ unit tests" OFF)
if(PEGSTRESS_BUILD_TESTS)
  include(FetchContent)
  # doctest 2.4.11 still asks for CMake 3.0, which CMake 4 refuses to accept
  # unless a floor is set for it.
  set(CMAKE_POLICY_VERSION_MINIMUM 3.5)
  FetchContent_Declare(doctest
    GIT_REPOSITORY https://github.com/doctest/doctest.git
    GIT_TAG v2.4.11
  )
  FetchContent_MakeAvailable(doctest)
  add_executable(core_tests core/tests/test_core.cpp)
  target_link_libraries(core_tests PRIVATE pegstress_core doctest::doctest)
  enable_testing()
  add_test(NAME core_tests COMMAND core_tests)
endif()
