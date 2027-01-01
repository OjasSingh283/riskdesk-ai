#include <cmath>
#include <iostream>
#include <vector>

#include "riskdesk/analytics.hpp"

namespace {
int failures = 0;

void check(bool condition, const char* name) {
    if (!condition) {
        std::cerr << "FAIL: " << name << '\n';
        ++failures;
    }
}

bool near(double a, double b) { return std::abs(a - b) < 0.011; }
}  // namespace

int main() {
    using namespace riskdesk;

    // RSI: monotonic gains -> 100; too-short series -> nullopt.
    std::vector<double> rising;
    for (int i = 0; i < 20; ++i) rising.push_back(100.0 + i);
    check(rsi(rising).has_value() && near(*rsi(rising), 100.0), "rsi rising");
    check(!rsi({1.0, 2.0, 3.0}).has_value(), "rsi short series");

    // Drawdown: 100 -> 120 -> 60 is a 50% peak-to-trough decline.
    check(near(max_drawdown_pct({100.0, 120.0, 60.0, 90.0}), 50.0), "max drawdown");
    check(near(max_drawdown_pct({}), 0.0), "drawdown empty");
    check(near(max_drawdown_pct({100.0, 110.0, 120.0}), 0.0), "drawdown none");

    // Sharpe: constant series has zero deviation -> 0; short -> nullopt.
    check(sharpe({100.0, 100.0, 100.0, 100.0}).has_value() &&
              near(*sharpe({100.0, 100.0, 100.0, 100.0}), 0.0),
          "sharpe flat");
    check(!sharpe({100.0, 101.0}).has_value(), "sharpe short series");
    const auto snapshot = risk_snapshot(rising, 25000.0, 100000.0);
    check(near(snapshot.position_concentration_pct, 25.0), "concentration");
    check(near(risk_snapshot(rising, 1.0, 0.0).position_concentration_pct, 0.0),
          "concentration zero equity");

    if (failures == 0) {
        std::cout << "all C++ analytics tests passed\n";
    }
    return failures == 0 ? 0 : 1;
}
