"""Event detection on a uniformly sampled series: thresholds with hysteresis, rate-of-change
spikes and a streaming rolling z-score."""
from collections import deque
from math import sqrt

import numpy as np
import pandas as pd

from .clean import runs

EPS = 1e-8


def finalize_z(x, mean, var):
    """z = (x - mean) / std, defined as 0 when the window is (numerically) flat."""
    std = np.sqrt(np.maximum(var, 0.0))
    flat = std <= EPS * (1 + np.abs(mean))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(flat, 0.0, (x - mean) / std)


class StreamingZScore:
    """Rolling z-score over the last `window` samples (population std, current sample included).
    Sliding Welford update: O(1) per sample, O(window) memory, so files can be fed chunk by chunk.
    NaN inputs produce NaN and do not enter the window."""

    def __init__(self, window: int):
        self.w = window
        self.buf = deque()
        self.mean = 0.0
        self.m2 = 0.0

    def update(self, chunk) -> np.ndarray:
        w, buf, mean, m2 = self.w, self.buf, self.mean, self.m2
        out = []
        nan = float("nan")
        for x in np.asarray(chunk, float).tolist():
            if x != x:  # NaN
                out.append(nan)
                continue
            if len(buf) < w:
                buf.append(x)
                d = x - mean
                mean += d / len(buf)
                m2 += d * (x - mean)
            else:
                old = buf.popleft()
                buf.append(x)
                new_mean = mean + (x - old) / w
                m2 += (x - old) * (x - new_mean + old - mean)
                mean = new_mean
            if len(buf) == w:  # scalar copy of finalize_z (numpy calls per sample are ~10x slower)
                std = sqrt(m2 / w) if m2 > 0 else 0.0
                out.append(0.0 if std <= EPS * (1 + abs(mean)) else (x - mean) / std)
            else:
                out.append(nan)
        self.mean, self.m2 = mean, m2
        return np.array(out)


def zscore_csv(path, column: str, window: int, chunksize: int = 100_000):
    """Yield z-scores of one CSV column chunk by chunk without loading the file."""
    det = StreamingZScore(window)
    for chunk in pd.read_csv(path, usecols=[column], chunksize=chunksize):
        yield det.update(chunk[column].to_numpy(float))


def merge_runs(s, e, max_gap: int):
    """Merge runs separated by at most max_gap samples."""
    if len(s) == 0:
        return s, e
    keep = np.r_[True, (s[1:] - e[:-1]) > max_gap]
    return s[keep], e[np.r_[keep[1:], True]]


def threshold_runs(x, on, off, high: bool, min_len: int, merge_len: int):
    """Hysteresis: enter when x crosses `on`, leave when it crosses back past `off`.
    Runs are merged if <= merge_len apart, then kept if >= min_len long. Returns (starts, ends)."""
    x = np.asarray(x, float)
    state = np.full(len(x), np.nan)
    if high:
        state[x < off] = 0
        state[x > on] = 1
    else:
        state[x > off] = 0
        state[x < on] = 1
    state = pd.Series(state).ffill().fillna(0).to_numpy()
    s, e = merge_runs(*runs(state == 1), merge_len)
    keep = (e - s) >= min_len
    return s[keep], e[keep]


def detect(df: pd.DataFrame, cfg: dict, engine: str, file: str) -> list[dict]:
    """All detectors on one cleaned, uniformly resampled log."""
    step = pd.Timedelta(cfg["interval"])
    dt = step.total_seconds()
    merge_len = int(pd.Timedelta(cfg["event_merge_gap"]) / step)
    idx, events = df.index, []

    def add(ch, typ, s, e, x, severity, peak_fn):
        for a, b in zip(s, e):
            seg = x[a:b]
            events.append(dict(engine=engine, file=file, channel=ch, type=typ,
                               start=idx[a], end=idx[b - 1] + step, duration_s=(b - a) * dt,
                               peak=round(float(peak_fn(seg)), 3), severity=severity(seg)))

    for ch, t in (cfg.get("thresholds") or {}).items():
        x = df[ch].to_numpy(float)
        high = t["direction"] == "high"
        s, e = threshold_runs(x, t["on"], t["off"], high,
                              int(pd.Timedelta(t["min_duration"]) / step), merge_len)
        peak = np.nanmax if high else np.nanmin
        crit = (lambda seg: "critical" if np.nanmax(seg) >= t["critical"] else "warning") if high else \
               (lambda seg: "critical" if np.nanmin(seg) <= t["critical"] else "warning")
        add(ch, f"{'high' if high else 'low'}_threshold", s, e, x, crit, peak)

    for ch, spec in cfg["channels"].items():
        if "roc_limit" not in spec:
            continue
        x = df[ch].to_numpy(float)
        rate = np.abs(np.diff(x, prepend=np.nan)) / dt
        s, e = merge_runs(*runs(rate > spec["roc_limit"]), merge_len)
        add(ch, "rate_of_change", s, e, np.r_[0, np.abs(np.diff(x))] / dt,
            lambda seg: "warning", np.nanmax)

    zc = cfg["zscore"]
    for ch in zc["channels"]:
        x = df[ch].to_numpy(float)
        z = StreamingZScore(zc["window"]).update(x)
        s, e = merge_runs(*runs(np.abs(z) > zc["threshold"]), merge_len)
        add(ch, "zscore_anomaly", s, e, np.nan_to_num(np.abs(z)), lambda seg: "info", np.max)
    return events


EVENT_COLUMNS = ["engine", "file", "channel", "type", "start", "end", "duration_s", "peak", "severity"]
