"""Capacity forecasting baselines with walk-forward validation and prediction intervals.

Models: naive, seasonal naive, moving average, linear trend (OLS on a recent window) and Holt's
additive-trend exponential smoothing (ETS(A,A,N)). ARIMA/Prophet/neural models are
optional extensions and are only kept when they beat these baselines on MASE.
"""

from math import sqrt


def naive(history, horizon, season=None):
    return [history[-1]] * horizon


def seasonal_naive(history, horizon, season=24):
    if len(history) < season:
        return naive(history, horizon)
    return [history[-season + (step % season)] for step in range(horizon)]


def linear_trend(history, horizon, season=None, window=96):
    recent = history[-window:]
    n = len(recent)
    if n < 2:
        return naive(history, horizon)
    mean_x, mean_y = (n - 1) / 2, sum(recent) / n
    sxx = sum((x - mean_x) ** 2 for x in range(n))
    slope = sum((x - mean_x) * (y - mean_y) for x, y in enumerate(recent)) / sxx
    intercept = mean_y - slope * mean_x
    return [intercept + slope * (n - 1 + step) for step in range(1, horizon + 1)]


def holt(history, horizon, season=None, alpha=0.3, beta=0.1):
    if len(history) < 3:
        return naive(history, horizon)
    level, trend = history[0], history[1] - history[0]
    for value in history[1:]:
        previous = level
        level = alpha * value + (1 - alpha) * (level + trend)
        trend = beta * (level - previous) + (1 - beta) * trend
    return [level + step * trend for step in range(1, horizon + 1)]


def moving_average(history, horizon, season=None, window=30):
    recent = history[-window:]
    return [sum(recent) / len(recent)] * horizon


MODELS = {"naive": naive, "seasonal_naive": seasonal_naive, "moving_average": moving_average,
          "linear_trend": linear_trend, "holt": holt}


def mae(actual, predicted):
    return sum(abs(a - p) for a, p in zip(actual, predicted)) / len(actual)


def rmse(actual, predicted):
    return sqrt(sum((a - p) ** 2 for a, p in zip(actual, predicted)) / len(actual))


def mase(actual, predicted, training, season=1):
    """Mean absolute scaled error against the in-sample (seasonal) naive forecast."""
    scale = sum(abs(training[i] - training[i - season]) for i in range(season, len(training)))
    scale /= max(1, len(training) - season)
    return mae(actual, predicted) / scale if scale else float("inf")


def walk_forward(series, model, horizon=6, start=None, step=6, season=24):
    """Rolling-origin evaluation: fit on [0, t), predict [t, t+h). No future data leaks."""
    start = start or max(season * 2, len(series) // 2)
    actual, predicted, residuals = [], [], []
    for origin in range(start, len(series) - horizon + 1, step):
        forecast = MODELS[model](series[:origin], horizon, season)
        truth = series[origin:origin + horizon]
        actual += truth
        predicted += forecast
        residuals += [a - p for a, p in zip(truth, forecast)]
    if not actual:
        raise ValueError("series too short for walk-forward evaluation")
    training = series[:start]
    return {"model": model, "points": len(actual), "mae": round(mae(actual, predicted), 4),
            "rmse": round(rmse(actual, predicted), 4),
            "mase": round(mase(actual, predicted, training, season if len(training) > season else 1), 4),
            "residuals": residuals}


def compare(series, horizon=6, season=24):
    results = {name: walk_forward(series, name, horizon, season=season) for name in MODELS}
    baseline = results["naive"]["mase"]
    best = min(results, key=lambda name: results[name]["mase"])
    return {"best": best, "beats_naive": results[best]["mase"] < baseline,
            "models": {name: {key: value for key, value in row.items() if key != "residuals"}
                       for name, row in results.items()},
            "residuals": results[best]["residuals"]}


def interval(forecast, residuals, coverage=0.9):
    """Empirical prediction interval from walk-forward residual quantiles."""
    ordered = sorted(residuals)
    low = ordered[int((1 - coverage) / 2 * (len(ordered) - 1))]
    high = ordered[int((1 + coverage) / 2 * (len(ordered) - 1))]
    return [(value + low, value + high) for value in forecast]


def time_to_threshold(history, limit, horizon=48, model="linear_trend", residuals=None, season=24):
    """Steps until the forecast (or its upper bound) crosses ``limit``; None if not in horizon."""
    forecast = MODELS[model](history, horizon, season)
    bounds = interval(forecast, residuals) if residuals else [(value, value) for value in forecast]
    point = next((step for step, value in enumerate(forecast, 1) if value >= limit), None)
    upper = next((step for step, (_, high) in enumerate(bounds, 1) if high >= limit), None)
    return {"limit": limit, "steps_point": point, "steps_upper_bound": upper, "model": model,
            "risk": "high" if point is not None else "elevated" if upper is not None else "low"}


def replicas_needed(rps_forecast, capacity_per_replica_rps, headroom=0.3, minimum=1, maximum=20):
    """Replicas to keep utilisation under (1 - headroom) for the forecast peak."""
    if capacity_per_replica_rps <= 0:
        raise ValueError("replica capacity must be positive")
    peak = max(rps_forecast)
    needed = int(-(-peak // (capacity_per_replica_rps * (1 - headroom))))
    return {"peak_rps": round(peak, 2), "capacity_per_replica_rps": capacity_per_replica_rps,
            "headroom": headroom, "replicas": max(minimum, min(maximum, needed)),
            "capped": needed > maximum}
