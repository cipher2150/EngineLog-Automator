"""Generate messy, realistic diesel-engine logs: one CSV per engine per day.

Writes <out>/<ENGINE>_<YYYY-MM-DD>.csv plus <out>/ground_truth/labels.csv with injected events.
Usage: python scripts/generate_sample_logs.py --out sample_data --engines 3 --days 2
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

HZ = 0.5  # one row every 2 s
CANON = ["rpm", "load_pct", "coolant_temp_C", "oil_pressure_bar", "exhaust_temp_C",
         "charge_air_pressure_bar", "fuel_rate_lph", "NOx_ppm"]
# header variants (applied per file) to exercise the alias mapping
HEADER_SETS = [
    {},
    {"timestamp": "Time", "rpm": "Engine Speed [rpm]", "load_pct": "Engine Load (%)",
     "coolant_temp_C": "Coolant Temp (F)", "oil_pressure_bar": "OilPress_psi", "NOx_ppm": "NOx"},
    {"timestamp": "DateTime", "rpm": "RPM", "exhaust_temp_C": "EGT_C",
     "charge_air_pressure_bar": "Boost_kPa", "fuel_rate_lph": "Fuel Rate"},
]


def make_day(rng, start, hours):
    n = int(hours * 3600 * HZ)
    t = pd.date_range(start, periods=n, freq="2s")
    # load: random plateaus (5-20 min) smoothed by a first-order lag
    load = np.empty(n)
    i = 0
    while i < n:
        seg = int(rng.uniform(300, 1200) * HZ)
        load[i:i + seg] = rng.uniform(20, 92)
        i += seg
    load = pd.Series(load).ewm(span=30).mean().to_numpy() + rng.normal(0, 1, n)
    warm = 1 - np.exp(-np.arange(n) / (900 * HZ))  # 15 min warm-up
    d = {
        "rpm": 700 + 11 * load + rng.normal(0, 8, n),
        "load_pct": load,
        "coolant_temp_C": 30 + (55 + 0.08 * load) * warm + rng.normal(0, 0.3, n),
        "oil_pressure_bar": 2.0 + 0.025 * load + rng.normal(0, 0.05, n),
        "exhaust_temp_C": 300 + 3.2 * load + rng.normal(0, 5, n),
        "charge_air_pressure_bar": 1.0 + 0.02 * load + rng.normal(0, 0.02, n),
        "fuel_rate_lph": 5 + 0.6 * load + rng.normal(0, 0.5, n),
        "NOx_ppm": 200 + 6 * load + rng.normal(0, 15, n),
    }
    return pd.DataFrame(d, index=t)


def inject(df, rng, engine, fname):
    """Inject labelled events, spikes, a stuck sensor and a long gap. Returns (df, labels)."""
    n, labels = len(df), []
    idx = df.index

    def label(ch, typ, a, b):
        labels.append(dict(engine=engine, file=fname, channel=ch, type=typ,
                           start=idx[a], end=idx[b - 1]))

    kinds = rng.choice(["overheat", "low_oil", "exhaust_overtemp"], size=2, replace=False)
    for k, frac in zip(kinds, (0.25, 0.45)):
        a = int(n * (frac + rng.uniform(0, 0.05)))
        if k == "overheat":  # ramp to ~111 C over 2 min, hold 3 min, recover over 2 min
            ramp, hold = int(120 * HZ), int(180 * HZ)
            base = df["coolant_temp_C"].iloc[a]
            prof = np.r_[np.linspace(base, 111, ramp), np.full(hold, 111.0), np.linspace(111, base, ramp)]
            df.iloc[a:a + len(prof), df.columns.get_loc("coolant_temp_C")] = prof + rng.normal(0, 0.3, len(prof))
            b = a + len(prof)
            label("coolant_temp_C", "overheating", a, b)
        elif k == "low_oil":  # abrupt drop to ~1.0 bar for 2 min
            b = a + int(120 * HZ)
            df.iloc[a:b, df.columns.get_loc("oil_pressure_bar")] = 1.0 + rng.normal(0, 0.05, b - a)
            label("oil_pressure_bar", "low_oil_pressure", a, b)
        else:  # exhaust over-temperature ~690-720 C for 3 min
            b = a + int(180 * HZ)
            df.iloc[a:b, df.columns.get_loc("exhaust_temp_C")] = 705 + rng.normal(0, 6, b - a)
            label("exhaust_temp_C", "exhaust_overtemp", a, b)

    # stuck sensor: 10 min flat line on a non-threshold channel
    ch = rng.choice(["NOx_ppm", "charge_air_pressure_bar"])
    a = int(n * 0.6)
    b = a + int(600 * HZ)
    df.iloc[a:b, df.columns.get_loc(ch)] = df[ch].iloc[a]
    label(ch, "stuck_sensor", a, b)

    # isolated sensor spikes (~0.05 % of rows, x3-x6)
    for _ in range(int(n * 0.0005)):
        r, c = rng.integers(0, n), rng.integers(0, len(CANON))
        df.iloc[r, c] *= rng.uniform(3, 6)

    # long gap (logger dropout 3-8 min) and a few single missing rows
    a = int(n * 0.8)
    b = a + int(rng.uniform(180, 480) * HZ)
    labels.append(dict(engine=engine, file=fname, channel="*", type="long_gap", start=idx[a], end=idx[b - 1]))
    keep = np.ones(n, bool)
    keep[a:b] = False
    keep[rng.integers(0, n, 20)] = False
    return df[keep], labels


def messify(df, rng, variant):
    """Duplicates, out-of-order rows, mixed timestamp formats, header/unit variants."""
    df = df.copy()
    df["timestamp"] = df.index
    df = df.reset_index(drop=True)
    dup = df.sample(frac=0.01, random_state=int(rng.integers(1e9)))
    df = pd.concat([df, dup]).sort_index(kind="stable").reset_index(drop=True)
    order = np.arange(len(df))
    for _ in range(5):  # reverse small blocks -> out-of-order rows
        a = int(rng.integers(0, len(df) - 10))
        order[a:a + 10] = order[a:a + 10][::-1]
    df = df.iloc[order].reset_index(drop=True)

    ts = df["timestamp"]
    fmt = variant % 4
    if fmt == 0:  # ISO, mixing 'T' and space separators
        iso_t = rng.random(len(df)) < 0.5
        df["timestamp"] = np.where(iso_t, ts.dt.strftime("%Y-%m-%dT%H:%M:%S"), ts.dt.strftime("%Y-%m-%d %H:%M:%S"))
    elif fmt == 1:
        df["timestamp"] = ts.dt.strftime("%d/%m/%Y %H:%M:%S")
    elif fmt == 2:
        df["timestamp"] = ts.astype("int64") // 10**9  # epoch seconds
    else:
        df["timestamp"] = ts.dt.strftime("%Y-%m-%d %H:%M:%S.%f").str[:-3]

    headers = HEADER_SETS[variant % len(HEADER_SETS)]
    if "Coolant Temp (F)" in headers.values():
        df["coolant_temp_C"] = df["coolant_temp_C"] * 9 / 5 + 32
    if "OilPress_psi" in headers.values():
        df["oil_pressure_bar"] = df["oil_pressure_bar"] / 0.0689476
    if "Boost_kPa" in headers.values():
        df["charge_air_pressure_bar"] = df["charge_air_pressure_bar"] * 100
    df = df[["timestamp", *CANON]].round(3)
    return df.rename(columns=headers)


def generate(out, engines=3, days=2, hours=6.0, seed=42):
    out = Path(out)
    (out / "ground_truth").mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    labels, variant = [], 0
    for e in range(1, engines + 1):
        engine = f"ENG{e:02d}"
        for d in range(days):
            day = pd.Timestamp("2026-01-05") + pd.Timedelta(days=d)
            fname = f"{engine}_{day:%Y-%m-%d}.csv"
            df = make_day(rng, day + pd.Timedelta(hours=7), hours)
            df, lab = inject(df, rng, engine, fname)
            messify(df, rng, variant).to_csv(out / fname, index=False)
            labels += lab
            variant += 1
    pd.DataFrame(labels).to_csv(out / "ground_truth" / "labels.csv", index=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="sample_data")
    p.add_argument("--engines", type=int, default=3)
    p.add_argument("--days", type=int, default=2)
    p.add_argument("--hours", type=float, default=6.0)
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()
    generate(a.out, a.engines, a.days, a.hours, a.seed)
