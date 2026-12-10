"""Write golden CSVs from the Python implementation for matlab/test_parity.m.
Parameters must match test_parity.m: hampel k=7 nsig=6; threshold on=5 off=3 high min_len=5 merge_len=3; z w=30."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from logtool.clean import hampel  # noqa: E402
from logtool.detect import StreamingZScore, threshold_runs  # noqa: E402

out = ROOT / "matlab" / "golden"
out.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(7)
n = 600
x = 2 * np.sin(np.arange(n) / 40) + rng.normal(0, 0.3, n)
x[[50, 51, 300, 455]] += [15, -12, 20, 9]   # spikes
x[100:140] += 8                              # long excursion -> event
x[200:204] += 8                              # too short -> dropped by min_len
x[400:420] += 8                              # two excursions 2 samples apart -> merged
x[422:440] += 8

y, o = hampel(x, 7, 6)
s, e = threshold_runs(x, 5, 3, True, min_len=5, merge_len=3)
z = StreamingZScore(30).update(x)

fmt = "%.12g"
pd.DataFrame({"x": x}).to_csv(out / "signal.csv", index=False, float_format=fmt)
pd.DataFrame({"y": y, "is_outlier": o.astype(int)}).to_csv(out / "hampel.csv", index=False, float_format=fmt)
pd.DataFrame({"start0": s, "end_excl": e}).to_csv(out / "events.csv", index=False)
pd.DataFrame({"i1": np.arange(30, n + 1), "z": z[29:]}).to_csv(out / "zscore.csv", index=False, float_format=fmt)
print(f"hampel outliers={o.sum()}, events={list(zip(s.tolist(), e.tolist()))}")
