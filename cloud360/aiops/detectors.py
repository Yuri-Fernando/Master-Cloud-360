"""Anomaly detectors, from static thresholds to optional Isolation Forest.

Every detector maps a list of floats to a list of booleans of the same length and only
uses past values to score the current point (no look-ahead), so results are valid for
online use. Start simple; keep a complex detector only when evaluation shows a gain.
"""

from math import log, sqrt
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

    The second online change detector is ``adwin`` below (stdlib, no ``river``).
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


class Adwin:
    """ADWIN (Bifet and Gavalda, 2007): adaptive window with a statistical cut test.

    Keeps the recent values in a window of at most ``max_window`` points. After each new
    value it tries every split into an older part W0 and a newer part W1 (at least
    ``min_side`` points each) and drops W0 when the means differ by more than

        eps = sqrt(2 / m * var * ln(2 / d)) + 2 / (3 m) * ln(2 / d),  m = 1 / (1/n0 + 1/n1), d = delta / n

    (the variance form of the bound). Values are divided by ``scale`` first, because the
    second term assumes values of order one. ``update`` returns the signed change in mean
    (newer minus older, in original units) when a cut happens, else 0.0. Cumulative sums
    make each update O(window); this is the exact test over a bounded window, not the
    exponential-histogram approximation, which only matters for unbounded streams.
    """

    def __init__(self, delta=0.002, scale=1.0, max_window=256, min_side=5):
        if not 0 < delta < 1 or scale <= 0:
            raise ValueError("delta must be in (0, 1) and scale positive")
        self.delta, self.scale, self.max_window, self.min_side = delta, scale, max_window, min_side
        self.window = []

    def update(self, value):
        self.window.append(value / self.scale)
        if len(self.window) > self.max_window:
            self.window.pop(0)
        window, n = self.window, len(self.window)
        if n < 2 * self.min_side:
            return 0.0
        total = sum(window)
        squares = sum(item * item for item in window)
        mean = total / n
        variance = max(squares / n - mean * mean, 0.0)
        log_term = log(2 * n / self.delta)
        best, left = None, 0.0
        for cut in range(1, n):
            left += window[cut - 1]
            n0, n1 = cut, n - cut
            if n0 < self.min_side or n1 < self.min_side:
                continue
            gap = (total - left) / n1 - left / n0
            m = 1 / (1 / n0 + 1 / n1)
            eps = sqrt(2 / m * variance * log_term) + 2 / (3 * m) * log_term
            if abs(gap) > eps and (best is None or abs(gap) > abs(best[1])):
                best = (cut, gap)
        if best is None:
            return 0.0
        del self.window[:best[0]]
        return best[1] * self.scale


def adwin(values, delta=0.002, warmup=20, max_window=256):
    """Flag points where ADWIN cuts its window because the recent mean went up.

    The scale comes from the warm-up points only (the median of their absolute values), so
    no future value is used; points inside the warm-up are never flagged.
    """
    scale = median(abs(item) for item in values[:warmup]) or 1.0 if values else 1.0
    detector = Adwin(delta=delta, scale=scale, max_window=max_window)
    return [detector.update(value) > 0 and index >= warmup for index, value in enumerate(values)]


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
    "adwin": "online_change",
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
        "adwin": adwin(values),
    }
    forest = isolation_forest(values)
    if forest is not None:
        results["isolation_forest"] = forest
    return results
