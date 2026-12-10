"""Per-engine KPIs."""
import numpy as np
import pandas as pd

LOAD_BINS = [0, 20, 40, 60, 80, 101]
LOAD_LABELS = ["0-20%", "20-40%", "40-60%", "60-80%", "80-100%"]


def engine_kpis(engine: str, df: pd.DataFrame, events: pd.DataFrame, dq: pd.DataFrame, cfg: dict):
    """Returns (kpi row, load histogram row in operating hours)."""
    dt_h = pd.Timedelta(cfg["interval"]).total_seconds() / 3600
    running = (df["rpm"] > cfg["running_rpm"]).to_numpy()
    op_h = running.sum() * dt_h
    fuel_l = float(np.nansum(df["fuel_rate_lph"].to_numpy()[running]) * dt_h)
    ev = events[events["engine"] == engine] if len(events) else events
    row = dict(engine=engine, files=int(dq["file"].nunique()), operating_hours=round(op_h, 2),
               fuel_l=round(fuel_l, 1), fuel_lph=round(fuel_l / op_h, 2) if op_h else np.nan,
               mean_load_pct=round(float(np.nanmean(df["load_pct"].to_numpy()[running])), 1) if op_h else np.nan)
    for ch, t in (cfg.get("thresholds") or {}).items():
        x = df[ch].to_numpy(float)
        beyond = x > t["on"] if t["direction"] == "high" else x < t["on"]
        row[f"min_beyond_{ch}"] = round(beyond.sum() * dt_h * 60, 1)
    row["events"] = len(ev)
    row["critical_events"] = int((ev["severity"] == "critical").sum()) if len(ev) else 0
    for typ in ("high_threshold", "low_threshold", "rate_of_change", "zscore_anomaly"):
        row[f"n_{typ}"] = int((ev["type"] == typ).sum()) if len(ev) else 0
    row["dq_score"] = round(float(dq["score"].mean()), 1)

    hist, _ = np.histogram(df["load_pct"].to_numpy()[running], bins=LOAD_BINS)
    load = dict(engine=engine, **{lab: round(h * dt_h, 2) for lab, h in zip(LOAD_LABELS, hist)})
    return row, load
