"""Rolling z-score implemented four ways, plus a runtime / peak-memory benchmark.

All four return the same array: NaN for the first w-1 samples, then z of the current sample
against the trailing window of w samples (population std)."""
import timeit
import tracemalloc

import numpy as np
import pandas as pd

from .detect import StreamingZScore, finalize_z

CHUNK = 100_000


def signal_chunks(n: int, seed: int = 0, chunk: int = CHUNK):
    """Synthetic sensor signal generated chunk by chunk (same values as signal(n))."""
    rng = np.random.default_rng(seed)
    for a in range(0, n, chunk):
        i = np.arange(a, min(a + chunk, n))
        yield 5 * np.sin(i / 500) + rng.standard_normal(len(i))


def signal(n: int, seed: int = 0) -> np.ndarray:
    return np.concatenate(list(signal_chunks(n, seed)))


def z_naive(x, w):
    """O(n*w) pure-Python loop."""
    xs = x.tolist()
    out = [float("nan")] * (w - 1)
    for i in range(w - 1, len(xs)):
        win = xs[i - w + 1:i + 1]
        m = sum(win) / w
        var = sum((v - m) ** 2 for v in win) / w
        out.append(float(finalize_z(xs[i], m, var)))
    return np.array(out)


def z_pandas(x, w):
    r = pd.Series(x).rolling(w)
    return finalize_z(x, r.mean().to_numpy(), r.var(ddof=0).to_numpy())


def z_numpy(x, w):
    """O(n) via cumulative sums; the data is centred first to limit cancellation in E[x^2]-E[x]^2."""
    shift = x.mean()
    c = x - shift
    cs = np.cumsum(np.r_[0.0, c])
    cs2 = np.cumsum(np.r_[0.0, c * c])
    mean = (cs[w:] - cs[:-w]) / w
    var = (cs2[w:] - cs2[:-w]) / w - mean ** 2
    out = np.full(len(x), np.nan)
    out[w - 1:] = finalize_z(c[w - 1:], mean, var)
    return out


def z_streaming(chunks, w):
    det = StreamingZScore(w)
    return np.concatenate([det.update(c) for c in chunks])


def _call(method, n, w, seed):
    """Run one method end to end, including producing the input, as a real file job would."""
    if method == "streaming":
        det = StreamingZScore(w)
        hits = 0
        for c in signal_chunks(n, seed):  # never holds more than one chunk
            hits += int(np.nansum(np.abs(det.update(c)) > 3))
        return hits
    x = signal(n, seed)
    return {"naive": z_naive, "pandas": z_pandas, "numpy": z_numpy}[method](x, w)


METHODS = ["naive", "pandas", "numpy", "streaming"]


def verify(n: int, w: int = 50, seed: int = 0, methods=METHODS) -> bool:
    x = signal(n, seed)
    ref = z_pandas(x, w)
    outs = {"naive": lambda: z_naive(x, w), "pandas": lambda: ref, "numpy": lambda: z_numpy(x, w),
            "streaming": lambda: z_streaming(signal_chunks(n, seed), w)}
    return all(np.allclose(outs[m](), ref, equal_nan=True, rtol=1e-6, atol=1e-6) for m in methods)


def run(sizes, w: int = 50, naive_max: int = 1_000_000, verify_max: int = 1_000_000, progress=print):
    """Returns a DataFrame: method, n, seconds (best of repeats), peak_mib (tracemalloc), verified."""
    rows = []
    for n in sizes:
        methods = [m for m in METHODS if m != "naive" or n <= naive_max]
        ok = verify(n, w, methods=methods) if n <= verify_max else verify(verify_max, w, methods=methods)
        for m in methods:
            repeats = 5 if n <= 100_000 else 1
            secs = min(timeit.repeat(lambda: _call(m, n, w, 0), number=1, repeat=repeats))
            tracemalloc.start()
            _call(m, n, w, 0)
            peak = tracemalloc.get_traced_memory()[1] / 2**20
            tracemalloc.stop()
            rows.append(dict(method=m, n=n, window=w, seconds=round(secs, 5), peak_mib=round(peak, 3), verified=ok))
            progress(f"{m:9s} n={n:>10,d}  {secs:9.4f} s  {peak:9.2f} MiB")
    return pd.DataFrame(rows)
