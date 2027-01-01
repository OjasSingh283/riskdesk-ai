cmake_minimum_required(VERSION 3.20)
project(riskdesk_analytics CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

add_library(riskdesk_analytics src/analytics.cpp)
target_include_directories(riskdesk_analytics PUBLIC include)
target_compile_options(riskdesk_analytics PRIVATE -Wall -Wextra -Wpedantic)

add_executable(riskdesk-analytics src/main.cpp)
target_link_libraries(riskdesk-analytics PRIVATE riskdesk_analytics)

enable_testing()
add_executable(riskdesk-analytics-tests tests/test_analytics.cpp)
target_link_libraries(riskdesk-analytics-tests PRIVATE riskdesk_analytics)
add_test(NAME analytics COMMAND riskdesk-analytics-tests)
