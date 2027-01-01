#pragma once

#include <cstddef>
#include <optional>
#include <vector>

namespace riskdesk {

// Mirrors app/services/analytics.py semantics exactly (same rounding), so
// results can be compared 1:1 with the Python implementation.
std::optional<double> rsi(const std::vector<double>& prices, std::size_t period = 14);
double max_drawdown_pct(const std::vector<double>& values);
std::optional<double> sharpe(const std::vector<double>& values,
                             double annual_risk_free = 0.04);

struct RiskSnapshot {
    std::optional<double> rolling_sharpe_ratio;
    double maximum_drawdown_pct;
    double position_concentration_pct;
    std::optional<double> rsi_14;
};

RiskSnapshot risk_snapshot(const std::vector<double>& prices, double position_value,
                           double equity);

}  // namespace riskdesk
