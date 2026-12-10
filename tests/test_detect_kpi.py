import numpy as np
import pandas as pd
from conftest import ROOT

from logtool.detect import StreamingZScore, threshold_runs, zscore_csv


def test_hysteresis_min_duration_and_merge():
    x = np.array([0, 6, 4, 6, 0, 0, 6, 6, 6, 0, 0, 0, 0, 0, 6, 0], float)
    # on=5 off=3: 1-3 stays in (4 is between off and on), 6-8 separate
    s, e = threshold_runs(x, 5, 3, True, min_len=1, merge_len=0)
    assert list(zip(s, e)) == [(1, 4), (6, 9), (14, 15)]
    s, e = threshold_runs(x, 5, 3, True, min_len=1, merge_len=2)  # gap of 2 merges first two
    assert list(zip(s, e)) == [(1, 9), (14, 15)]
    s, e = threshold_runs(x, 5, 3, True, min_len=3, merge_len=0)
    assert list(zip(s, e)) == [(1, 4), (6, 9)]
    s, e = threshold_runs(-x, -5, -3, False, min_len=1, merge_len=0)  # low direction
    assert list(zip(s, e)) == [(1, 4), (6, 9), (14, 15)]


def test_streaming_chunked_equals_pandas(tmp_path):
    x = np.random.default_rng(2).normal(0, 1, 5000) + np.sin(np.arange(5000) / 50)
    r = pd.Series(x).rolling(60)
    ref = ((x - r.mean()) / r.std(ddof=0)).to_numpy()
    whole = StreamingZScore(60).update(x)
    p = tmp_path / "x.csv"
    pd.DataFrame({"v": x}).to_csv(p, index=False)
    chunked = np.concatenate(list(zscore_csv(p, "v", 60, chunksize=333)))
    assert np.allclose(whole, ref, equal_nan=True)
    assert np.allclose(chunked, ref, equal_nan=True)


def test_detects_every_labelled_event(result):
    labels = pd.read_csv(ROOT / "sample_data/ground_truth/labels.csv", parse_dates=["start", "end"])
    ev = result.events
    for lab in labels[labels["type"].isin(["overheating", "low_oil_pressure", "exhaust_overtemp"])].itertuples():
        hit = ev[(ev["file"] == lab.file) & (ev["channel"] == lab.channel) & ev["type"].str.endswith("threshold")
                 & (ev["start"] <= lab.end) & (ev["end"] >= lab.start)]
        assert len(hit) == 1, lab
    # no threshold false positives
    assert ev["type"].str.endswith("threshold").sum() == 12


def test_kpis(result):
    k = result.kpis.set_index("engine")
    assert list(k.index) == ["ENG01", "ENG02", "ENG03"]
    assert k["operating_hours"].between(11, 12).all()  # 2 days x 6 h minus gaps
    assert k["fuel_lph"].between(20, 60).all()
    lh = result.load_hist.set_index("engine").sum(axis=1)
    assert np.allclose(lh, k["operating_hours"], atol=0.05)
