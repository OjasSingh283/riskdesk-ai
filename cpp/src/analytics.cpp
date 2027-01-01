#include "riskdesk/analytics.hpp"

#include <algorithm>
#include <cmath>

namespace riskdesk {
namespace {

double round2(double value) { return std::round(value * 100.0) / 100.0; }

}  // namespace

std::optional<double> rsi(const std::vector<double>& prices, std::size_t period) {
    if (prices.size() <= period) {
        return std::nullopt;
    }
    double gains = 0.0;
    double losses = 0.0;
    const std::size_t start = prices.size() - period;
    for (std::size_t i = start; i < prices.size(); ++i) {
        const double change = prices[i] - prices[i - 1];
        gains += std::max(change, 0.0);
        losses += std::max(-change, 0.0);
    }
    gains /= static_cast<double>(period);
    losses /= static_cast<double>(period);
    if (losses == 0.0) {
        return 100.0;
    }
    return round2(100.0 - (100.0 / (1.0 + gains / losses)));
}

double max_drawdown_pct(const std::vector<double>& values) {
    if (values.empty()) {
        return 0.0;
    }
    double peak = values.front();
    double worst = 0.0;
    for (double value : values) {
        peak = std::max(peak, value);
        if (peak != 0.0) {
            worst = std::min(worst, (value - peak) / peak);
        }
    }
    return round2(std::abs(worst) * 100.0);
}

std::optional<double> sharpe(const std::vector<double>& values, double annual_risk_free) {
    if (values.size() < 3) {
        return std::nullopt;
    }
    std::vector<double> returns;
    returns.reserve(values.size() - 1);
    for (std::size_t i = 1; i < values.size(); ++i) {
        if (values[i - 1] != 0.0) {
            returns.push_back(values[i] / values[i - 1] - 1.0);
        }
    }
    if (returns.size() < 2) {
        return std::nullopt;
    }
    double mean = 0.0;
    for (double r : returns) {
        mean += r;
    }
    mean /= static_cast<double>(returns.size());
    double variance = 0.0;
    for (double r : returns) {
        variance += (r - mean) * (r - mean);
    }
    variance /= static_cast<double>(returns.size() - 1);
    const double deviation = std::sqrt(variance);
    if (deviation == 0.0) {
        return 0.0;
    }
    return round2(((mean - annual_risk_free / 252.0) / deviation) * std::sqrt(252.0));
}

RiskSnapshot risk_snapshot(const std::vector<double>& prices, double position_value,
                           double equity) {
    return RiskSnapshot{
        sharpe(prices),
        max_drawdown_pct(prices),
        equity != 0.0 ? round2(position_value / equity * 100.0) : 0.0,
        rsi(prices),
    };
}

}  // namespace riskdesk
