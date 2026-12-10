import io

import numpy as np
import pandas as pd

from logtool.clean import hampel, interpolate_short, run_lengths, stuck_mask
from logtool.ingest import parse_timestamps, read_log


def test_header_aliases_and_unit_conversion(cfg):
    csv = "Time,Engine Speed [rpm],Coolant Temp (F),OilPress_psi,Junk\n2026-01-05 07:00:00,1500,212,14.5038,1\n"
    df, info = read_log(io.StringIO(csv), cfg, name="ENG07_2026-01-05.csv")
    assert info["engine"] == "ENG07" and info["unmapped"] == "Junk"
    row = df.iloc[0]
    assert row["rpm"] == 1500
    assert abs(row["coolant_temp_C"] - 100) < 0.01
    assert abs(row["oil_pressure_bar"] - 1.0) < 0.001
    assert np.isnan(row["NOx_ppm"])  # missing channel kept as NaN


def test_timestamp_formats():
    want = pd.Timestamp("2026-01-05 07:00:02")
    for s in (["2026-01-05T07:00:02", "2026-01-05 07:00:02"], ["05/01/2026 07:00:02"] * 2,
              ["2026-01-05 07:00:02.000"] * 2):
        assert (parse_timestamps(pd.Series(s)) == want).all(), s
    assert parse_timestamps(pd.Series([want.timestamp()]))[0] == want


def test_hampel_removes_spike_keeps_step():
    x = np.r_[np.zeros(50), np.ones(50) * 10] + np.random.default_rng(0).normal(0, 0.1, 100)
    x[20] = 50
    y, out = hampel(x, 7, 6)
    assert out[20] and abs(y[20]) < 1
    assert out.sum() == 1  # the step edge is not an outlier


def test_stuck_and_gaps():
    x = np.random.default_rng(1).normal(0, 1, 200)
    x[50:100] = 3.0
    st = stuck_mask(x, 30, 1e-6)
    assert st[50:100].all() and st.sum() == 50
    assert list(run_lengths([0, 1, 1, 0, 1])) == [0, 2, 2, 0, 1]
    y = np.arange(20, dtype=float)
    y[3:5] = np.nan   # short -> filled
    y[8:18] = np.nan  # long -> kept
    f, filled = interpolate_short(y, 3)
    assert np.allclose(f[3:5], [3, 4]) and np.isnan(f[8:18]).all() and filled.sum() == 2


def test_quality_summary(result):
    f = result.dq_files
    assert len(f) == 6 and (f["duplicates"] > 0).all() and (f["out_of_order"] > 0).all()
    assert (f["long_gaps"] == 1).all() and f["unmapped_columns"].eq("").all()
    c = result.dq_channels
    assert c["score"].between(0, 100).all()
    assert c.loc[c["stuck"] > 0, "channel"].isin(["NOx_ppm", "charge_air_pressure_bar"]).all()
