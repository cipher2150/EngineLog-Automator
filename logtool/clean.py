"""Sort, de-duplicate, resample, gap-fill and de-spike one log; report data quality."""
import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view


def runs(mask) -> tuple[np.ndarray, np.ndarray]:
    """Start (inclusive) and end (exclusive) indices of each True run."""
    d = np.diff(np.r_[0, np.asarray(mask, np.int8), 0])
    return np.flatnonzero(d == 1), np.flatnonzero(d == -1)


def run_lengths(mask) -> np.ndarray:
    """Length of the True run each element belongs to (0 where False)."""
    mask = np.asarray(mask, bool)
    s, e = runs(mask)
    out = np.zeros(len(mask), int)
    out[mask] = np.repeat(e - s, e - s)
    return out


def hampel(x, half_window: int, n_sigmas: float, block: int = 50_000):
    """Hampel filter: points further than n_sigmas*MAD-sigma from the rolling median are replaced
    by that median. Edges are mirror-padded (reflect, end value not repeated). Returns (filtered, outlier_mask)."""
    x = np.asarray(x, float)
    k, n = half_window, len(x)
    if n <= k:  # too short to mirror-pad
        return x.copy(), np.zeros(n, bool)
    xp = np.pad(x, k, mode="reflect")
    med = np.empty(n)
    sig = np.empty(n)
    for i in range(0, n, block):  # bounded memory: block * (2k+1) values at a time
        v = sliding_window_view(xp[i:i + block + 2 * k], 2 * k + 1)
        m = np.median(v, axis=1)
        med[i:i + len(m)] = m
        sig[i:i + len(m)] = 1.4826 * np.median(np.abs(v - m[:, None]), axis=1)
    out = np.abs(x - med) > n_sigmas * sig  # NaN anywhere in the window -> never an outlier
    y = x.copy()
    y[out] = med[out]
    return y, out


def stuck_mask(x, window: int, min_std: float) -> np.ndarray:
    """Flag every sample inside a window of `window` samples whose std is below min_std."""
    flat = (pd.Series(x).rolling(window).std(ddof=0) < min_std).to_numpy()
    return np.convolve(flat, np.ones(window), "full")[window - 1:] > 0


def interpolate_short(x, max_len: int):
    """Linearly fill interior NaN runs of at most max_len samples. Returns (filled, fill_mask)."""
    x = x.copy()
    nan = np.isnan(x)
    valid = np.flatnonzero(~nan)
    fill = (run_lengths(nan) > 0) & (run_lengths(nan) <= max_len)
    if len(valid) < 2:
        return x, np.zeros(len(x), bool)
    pos = np.arange(len(x))
    fill &= (pos > valid[0]) & (pos < valid[-1])
    x[fill] = np.interp(pos[fill], valid, x[valid])
    return x, fill


def resample_mean(df: pd.DataFrame, step: pd.Timedelta) -> pd.DataFrame:
    """Same as df.set_index('timestamp').resample(step).mean() for sorted timestamps, but one channel
    at a time with np.bincount: peak memory stays a few column-sizes instead of ~6x the frame."""
    t = df["timestamp"].to_numpy("datetime64[ns]")
    t0 = pd.Timestamp(t[0]).floor(step)
    idx = (t - t0.to_datetime64()) // step.to_timedelta64()
    n = int(idx[-1]) + 1
    out = {}
    for ch in df.columns.drop("timestamp"):
        x = df[ch].to_numpy(np.float64)
        ok = ~np.isnan(x)
        with np.errstate(invalid="ignore", divide="ignore"):
            out[ch] = (np.bincount(idx[ok], x[ok], n) / np.bincount(idx[ok], minlength=n)).astype(np.float32)
    return pd.DataFrame(out, index=pd.date_range(t0, periods=n, freq=step, name="timestamp"))


def clean_log(df: pd.DataFrame, info: dict, cfg: dict):
    """Returns (cleaned frame on a fixed time grid, file-quality row, channel-quality rows, gap rows)."""
    file, engine = info["file"], info["engine"]
    bad_ts = int(df["timestamp"].isna().sum())
    df = df.dropna(subset=["timestamp"])
    out_of_order = int((df["timestamp"].diff() < pd.Timedelta(0)).sum())
    df = df.sort_values("timestamp", kind="stable")
    dup = df["timestamp"].duplicated()
    df = df[~dup]
    if df.empty:
        raise ValueError(f"{file}: no valid timestamps")

    step = pd.Timedelta(cfg["interval"])
    rs = resample_mean(df, step)
    del df
    max_len = int(pd.Timedelta(cfg["max_interp_gap"]) / step)

    gaps = []
    s, e = runs(rs.isna().all(axis=1).to_numpy())
    for a, b in zip(s, e):
        if b - a > max_len:
            gaps.append(dict(file=file, engine=engine, start=rs.index[a], end=rs.index[b - 1],
                             duration_s=(b - a) * step.total_seconds()))

    channels, n = [], len(rs)
    for ch in cfg["channels"]:
        x = rs[ch].to_numpy(float)
        missing = np.isnan(x)
        stuck = stuck_mask(x, cfg["stuck"]["window"], cfg["stuck"]["min_std"])
        x[stuck] = np.nan
        x, outl = hampel(x, cfg["hampel"]["half_window"], cfg["hampel"]["n_sigmas"])
        x, filled = interpolate_short(x, max_len)
        rs[ch] = x.astype(np.float32)
        genuine = ~(missing | stuck | outl | np.isnan(x) | filled)
        pct = 100.0 / max(n, 1)
        channels.append(dict(
            file=file, engine=engine, channel=ch, samples=n,
            pct_missing=round(missing.sum() * pct, 2), interpolated=int(filled.sum()),
            outliers=int(outl.sum()), stuck=int(stuck.sum()),
            pct_missing_after=round(np.isnan(x).sum() * pct, 2),
            score=round(genuine.sum() * pct, 1)))

    file_row = dict(file=file, engine=engine, rows_raw=info["rows_raw"], bad_timestamps=bad_ts,
                    duplicates=int(dup.sum()), out_of_order=out_of_order, samples=n,
                    long_gaps=len(gaps), gap_minutes=round(sum(g["duration_s"] for g in gaps) / 60, 1),
                    unmapped_columns=info["unmapped"],
                    score=round(float(np.mean([c["score"] for c in channels])), 1))
    return rs, file_row, channels, gaps
