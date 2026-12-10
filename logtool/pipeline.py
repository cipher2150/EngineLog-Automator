"""End-to-end run: ingest -> clean -> detect -> KPIs. Shared by CLI, web app and desktop GUI."""
import io
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .clean import clean_log
from .detect import EVENT_COLUMNS, detect
from .ingest import read_log
from .kpi import engine_kpis


@dataclass
class Result:
    data: dict            # engine -> cleaned frame (all its files, time index)
    dq_files: pd.DataFrame
    dq_channels: pd.DataFrame
    gaps: pd.DataFrame
    events: pd.DataFrame
    kpis: pd.DataFrame
    load_hist: pd.DataFrame
    config: dict = field(repr=False)

    def cleaned_csv(self, chunk: int = 50_000) -> bytes:
        """Written in slices so the text never exists twice for the whole data set."""
        buf = io.BytesIO()
        for e, d in self.data.items():
            for a in range(0, len(d), chunk):
                part = d.iloc[a:a + chunk].round(3)
                part.insert(0, "engine", e)
                buf.write(part.to_csv(header=buf.tell() == 0).encode())
        return buf.getvalue()


def run(sources, cfg: dict, progress=None) -> Result:
    """sources: paths, or (name, file-like) pairs. progress(fraction, message) is optional."""
    progress = progress or (lambda f, m: None)
    items = [(Path(s).name, s) if not isinstance(s, tuple) else s for s in sources]
    if not items:
        raise ValueError("no input files")
    per_engine, dq_f, dq_c, gaps, events = {}, [], [], [], []
    for i, (name, src) in enumerate(items):
        progress(i / (len(items) + 1), f"Processing {name}")
        # no local name for the raw frame, so clean_log can free it as soon as it has a sorted copy
        df, frow, crows, g = clean_log(*read_log(src, cfg, name), cfg)
        events += detect(df, cfg, frow["engine"], name)
        per_engine.setdefault(frow["engine"], []).append(df)
        dq_f.append(frow)
        dq_c += crows
        gaps += g

    progress(len(items) / (len(items) + 1), "Computing KPIs")
    data = {e: pd.concat(dfs).sort_index() for e, dfs in sorted(per_engine.items())}
    ev = pd.DataFrame(events, columns=EVENT_COLUMNS).sort_values(["engine", "start"], ignore_index=True)
    dq_c = pd.DataFrame(dq_c)
    kpis, loads = zip(*(engine_kpis(e, d, ev, dq_c[dq_c["engine"] == e], cfg) for e, d in data.items()))
    progress(1.0, "Done")
    return Result(data, pd.DataFrame(dq_f), dq_c,
                  pd.DataFrame(gaps, columns=["file", "engine", "start", "end", "duration_s"]),
                  ev, pd.DataFrame(kpis), pd.DataFrame(loads), cfg)
