// CLI: reads whitespace-separated prices from stdin (or generates a
// deterministic series with --generate N) and prints the risk snapshot as
// JSON. Used by scripts/benchmark_analytics.py for Python comparison.
#include <cmath>
#include <iostream>
#include <string>
#include <vector>

#include "riskdesk/analytics.hpp"

namespace {

void print_optional(const char* key, const std::optional<double>& value, bool last) {
    std::cout << '"' << key << "\": ";
    if (value.has_value()) {
        std::cout << *value;
    } else {
        std::cout << "null";
    }
    if (!last) {
        std::cout << ", ";
    }
}

}  // namespace

int main(int argc, char** argv) {
    std::vector<double> prices;
    int iterations = 1;
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--generate" && i + 1 < argc) {
            const int n = std::stoi(argv[++i]);
            double price = 100.0;
            for (int j = 0; j < n; ++j) {
                price *= 1.0 + 0.001 * std::sin(static_cast<double>(j) * 0.37) +
                         0.0004 * std::cos(static_cast<double>(j) * 1.13);
                prices.push_back(price);
            }
        } else if (arg == "--iterations" && i + 1 < argc) {
            iterations = std::stoi(argv[++i]);
        }
    }
    if (prices.empty()) {
        double value = 0.0;
        while (std::cin >> value) {
            prices.push_back(value);
        }
    }

    riskdesk::RiskSnapshot snapshot{};
    for (int i = 0; i < iterations; ++i) {
        snapshot = riskdesk::risk_snapshot(prices, 25000.0, 100000.0);
    }

    std::cout << '{';
    print_optional("rolling_sharpe_ratio", snapshot.rolling_sharpe_ratio, false);
    std::cout << "\"maximum_drawdown_pct\": " << snapshot.maximum_drawdown_pct << ", ";
    std::cout << "\"position_concentration_pct\": " << snapshot.position_concentration_pct
              << ", ";
    print_optional("rsi_14", snapshot.rsi_14, true);
    std::cout << "}\n";
    return 0;
}
