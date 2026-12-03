"""Anomaly detectors, from static thresholds to optional Isolation Forest.

Every detector maps a list of floats to a list of booleans of the same length and only
uses past values to score the current point (no look-ahead), so results are valid for
online use. Start simple; keep a complex detector only when evaluation shows a gain.
"""

from math import sqrt
from statistics import median


def _window(values, index, size):
    return values[max(0, index - size):index]


def static_threshold(values, limit):
    """Traditional monitoring: fixed limit chosen by an operator."""
    return [value > limit for value in values]


def dynamic_threshold(values, window=60, quantile=0.99, margin=1.2, warmup=20):
    """Rolling empirical quantile of the recent past, multiplied by a safety margin."""
    flags = []
    for index, value in enumerate(values):
        past = sorted(_window(values, index, window))
        if len(past) < warmup:
            flags.append(False)
            continue
        position = min(len(past) - 1, int(quantile * (len(past) - 1)))
        flags.append(value > past[position] * margin)
    return flags


def moving_average(values, window=30, factor=1.5, warmup=10):
    flags = []
    for index, value in enumerate(values):
        past = _window(values, index, window)
        flags.append(len(past) >= warmup and value > factor * (sum(past) / len(past)))
    return flags


def ewma(values, alpha=0.2, k=4.0, warmup=15):
    """EWMA control chart with an exponentially weighted variance."""
    flags, mean, variance = [], None, 0.0
    for index, value in enumerate(values):
        if mean is None:
            mean = value
            flags.append(False)
            continue
        deviation = value - mean
        flags.append(index >= warmup and abs(deviation) > k * sqrt(variance) and deviation > 0)
        if not flags[-1]:
            mean += alpha * deviation
            variance = (1 - alpha) * (variance + alpha * deviation * deviation)
    return flags


def zscore(values, window=60, k=4.0, warmup=20):
    flags = []
    for index, value in enumerate(values):
        past = _window(values, index, window)
        if len(past) < warmup:
            flags.append(False)
            continue
        mu = sum(past) / len(past)
        sigma = sqrt(sum((item - mu) ** 2 for item in past) / (len(past) - 1)) or 1e-9
        flags.append((value - mu) / sigma > k)
    return flags


def mad(values, window=60, k=6.0, warmup=20):
    """Median absolute deviation: robust to the outliers that inflate a z-score baseline."""
    flags = []
    for index, value in enumerate(values):
        past = _window(values, index, window)
        if len(past) < warmup:
            flags.append(False)
            continue
        center = median(past)
        spread = median(abs(item - center) for item in past) * 1.4826 or 1e-9
        flags.append((value - center) / spread > k)
    return flags


def page_hinkley(values, delta=0.005, threshold=0.5, warmup=15):
    """Online change detection (Page-Hinkley) for upward mean shifts.

    ADWIN needs the optional ``river`` package; Page-Hinkley is the stdlib online
    change detector used here and is reported under its own name.
    """
    flags, mean, cumulative, minimum, count = [], 0.0, 0.0, 0.0, 0
    for value in values:
        count += 1
        mean += (value - mean) / count
        cumulative += value - mean - delta
        minimum = min(minimum, cumulative)
        alarm = count > warmup and cumulative - minimum > threshold
        flags.append(alarm)
        if alarm:
            mean, cumulative, minimum, count = value, 0.0, 0.0, 1
    return flags


def isolation_forest(values, window=8, contamination=0.03, seed=7, train_fraction=0.3):
    """Multivariate-by-lag Isolation Forest, trained on the first part of the series.

    Returns None when scikit-learn is unavailable (for example in ``-S`` test runs).
    """
    try:
        from sklearn.ensemble import IsolationForest
    except ImportError:
        return None
    rows = [values[max(0, index - window + 1):index + 1] for index in range(len(values))]
    rows = [[row[0]] * (window - len(row)) + row for row in rows]
    cut = max(window * 4, int(len(rows) * train_fraction))
    model = IsolationForest(contamination=contamination, random_state=seed, n_estimators=100)
    model.fit(rows[:cut])
    predictions = model.predict(rows)
    flags = [bool(label == -1) and row[-1] > median(values[:cut]) for label, row in zip(predictions, rows)]
    for index in range(cut):
        flags[index] = False
    return flags


DETECTORS = {
    "static_threshold": "traditional",
    "dynamic_threshold": "statistical",
    "moving_average": "statistical",
    "ewma": "statistical",
    "zscore": "statistical",
    "mad": "statistical",
    "page_hinkley": "online_change",
    "isolation_forest": "ml",
}


def run_all(values, static_limit):
    results = {
        "static_threshold": static_threshold(values, static_limit),
        "dynamic_threshold": dynamic_threshold(values),
        "moving_average": moving_average(values),
        "ewma": ewma(values),
        "zscore": zscore(values),
        "mad": mad(values),
        "page_hinkley": page_hinkley(values, threshold=max(0.5, 3 * (median(values) or 1.0))),
    }
    forest = isolation_forest(values)
    if forest is not None:
        results["isolation_forest"] = forest
    return results
