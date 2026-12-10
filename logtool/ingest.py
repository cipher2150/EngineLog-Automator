"""Read raw CSV logs and map their columns to canonical channel names and units."""
import re
from pathlib import Path

import numpy as np
import pandas as pd


def norm(name) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def column_map(cfg) -> dict:
    """normalised header -> (canonical name, scale, offset); canonical = raw * scale + offset."""
    m = {norm(a): ("timestamp", 1.0, 0.0) for a in cfg["timestamp_aliases"]}
    for ch, spec in cfg["channels"].items():
        for a in [ch, *spec.get("aliases", [])]:
            m[norm(a)] = (ch, 1.0, 0.0)
        for a, (scale, offset) in (spec.get("convert") or {}).items():
            m[norm(a)] = (ch, float(scale), float(offset))
    return m


def parse_timestamps(s: pd.Series) -> pd.Series:
    """Epoch seconds, ISO 8601 (T or space), dd/mm/yyyy, or a per-row mix of them."""
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_datetime(s, unit="s", errors="coerce")
    s = s.astype(str).str.strip()
    ts = pd.to_datetime(s, format="ISO8601", errors="coerce")
    if ts.isna().mean() > 0.5:
        ts = pd.to_datetime(s, format="%d/%m/%Y %H:%M:%S", errors="coerce")
    bad = ts.isna() & s.ne("") & s.ne("nan")
    if bad.any():  # slow path only for the leftovers
        ts[bad] = pd.to_datetime(s[bad], format="mixed", dayfirst=True, errors="coerce")
    return ts


def engine_id(name: str) -> str:
    """ENG01_2026-01-05.csv -> ENG01"""
    return Path(name).stem.split("_")[0]


def list_logs(folder) -> list[Path]:
    return sorted(Path(folder).glob("*.csv"))


def read_log(src, cfg, name: str | None = None, chunksize: int = 20_000) -> tuple[pd.DataFrame, dict]:
    """src is a path or a file-like object (e.g. a Streamlit upload). Returns canonical frame + info.
    Read in chunks so raw timestamp strings never exist for the whole file at once; values kept as float32."""
    name = name or Path(src).name
    cmap = column_map(cfg)
    header = pd.read_csv(src, nrows=0).columns
    if hasattr(src, "seek"):
        src.seek(0)
    used, seen = [], set()
    for c in header:  # first column mapping to a channel wins
        if norm(c) in cmap and cmap[norm(c)][0] not in seen:
            used.append(c)
            seen.add(cmap[norm(c)][0])
    unmapped = [c for c in header if c not in used]
    if "timestamp" not in seen:
        raise ValueError(f"{name}: no timestamp column (looked for {cfg['timestamp_aliases']})")
    parts = []
    for raw in pd.read_csv(src, usecols=used, chunksize=chunksize):  # unmapped columns never loaded
        out = {}
        for col in used:
            ch, scale, offset = cmap[norm(col)]
            if ch == "timestamp":
                out[ch] = parse_timestamps(raw[col])
            else:
                out[ch] = pd.to_numeric(raw[col], errors="coerce").astype("float32") * scale + offset
        parts.append(pd.DataFrame(out))
    if not parts:
        raise ValueError(f"{name}: no data rows")
    df = pd.concat(parts, ignore_index=True)
    del parts
    for ch in cfg["channels"]:
        if ch not in df:
            df[ch] = np.float32(np.nan)
    info = dict(file=name, engine=engine_id(name), rows_raw=len(df), unmapped=", ".join(map(str, unmapped)))
    cols = ["timestamp", *cfg["channels"]]
    return (df if list(df.columns) == cols else df[cols]), info
