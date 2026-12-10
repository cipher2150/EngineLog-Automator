# EngineLog Automator

Automated cleaning, analysis and reporting of raw diesel-engine / ECU time-series logs:
**a hosted web app, a Windows desktop app and a CLI, all built on one Python core.**

**Live demo:** `https://<your-service>.onrender.com` *(placeholder: free tier, see [cold starts](#free-tier-cold-starts))*
**Windows app:** [download `EngineLogAutomator.exe` from GitHub Releases](../../releases/latest)

![Web app screenshot](docs/screenshot_web.png) <!-- placeholder: add a screenshot or GIF -->

## The problem

Engine test-bed and field logs come as dozens of CSVs per week, one per engine per day, from loggers that
disagree on headers (`RPM` vs `Engine Speed [rpm]`), units (°F vs °C, psi vs bar), timestamp formats
(ISO, `dd/mm/yyyy`, epoch) and clock behaviour (duplicates, out-of-order rows, dropouts). Sensors spike and get stuck.
Doing this by hand means opening each file, fixing columns, eyeballing plots for over-temperature or low oil pressure,
and copying numbers into a report. That is slow and error-prone, and two engineers rarely do it the same way twice.

EngineLog Automator does the whole job in one deterministic pass, driven by `config.yaml`:

| Step | What happens |
|---|---|
| Ingest | header aliases + unit conversion to canonical channels, robust timestamp parsing, chunked reading |
| Clean | sort, de-duplicate, resample to a fixed grid, interpolate short gaps, flag long gaps, Hampel de-spiking, stuck-sensor detection |
| Quality | per-file and per-channel data-quality summary and a 0-100 score (share of genuine readings) |
| Detect | threshold events with hysteresis + minimum duration + merging, rate-of-change spikes, streaming rolling z-score |
| KPIs | operating hours, load histogram, fuel per hour, time beyond thresholds, event counts, data-quality score |
| Report | Excel (formatted sheets, conditional formatting, native charts), PDF (summary page + one page per engine), cleaned CSV |

## Architecture

```mermaid
flowchart LR
    subgraph core["logtool (shared core)"]
        I[ingest.py] --> C[clean.py] --> D[detect.py] --> K[kpi.py] --> R[report.py]
        P[pipeline.py] -.orchestrates.-> I
        B[benchmark.py]
        Y[(config.yaml)]
    end
    W["Streamlit web app<br/>app_web/ (Render)"] --> P
    G["Tkinter desktop app<br/>app_desktop/ (.exe)"] --> P
    L["Typer CLI<br/>cli.py"] --> P
    W --> B
    M["matlab/ (Octave parity)"] -. golden CSVs .- D
```

```
logtool/            core package: ingest, clean, detect, kpi, report, benchmark, pipeline, config.yaml
app_web/            Streamlit app: Home (pipeline), pages/Benchmarks, pages/About
app_desktop/        Tkinter GUI + PyInstaller spec + icon
cli.py              logtool run <folder> --config config.yaml --out report.xlsx
matlab/             hampel_filter.m, detect_threshold_events.m, rolling_zscore.m, test_parity.m, golden/
sample_data/        6 generated logs (3 engines x 2 days, 4.8 MB) + ground_truth/labels.csv
scripts/            generate_sample_logs.py, make_golden.py, profile_run.py
benchmarks/         run_benchmarks.py, results.csv, results.png
tests/              pytest suite
```

## Results

### Detection accuracy on the sample data

The generator injects labelled events (`sample_data/ground_truth/labels.csv`). On the committed sample set the
pipeline finds **12 of 12** overheating / low-oil-pressure / exhaust-over-temperature events with **0 false
threshold alarms**, all 6 stuck sensors and all 6 long logger dropouts. `tests/test_detect_kpi.py` enforces this.

### Time saved

| Job | Manual (estimate) | EngineLog Automator |
|---|---|---|
| 30 files (10 engines x 3 days, 24 MB, 324 k samples) → cleaned data, 241 events, Excel + PDF | ~15 min/file ≈ **7.5 h** | **15 s** (`logtool run`, Apple M-series laptop) |
| One 50 MB file (666 k rows) → full pipeline + Excel + PDF + cleaned CSV | n/a | 20 s |

The manual estimate assumes an engineer opening a CSV, fixing headers/units, plotting key channels, scanning for
excursions and copying KPIs into a template. Reproduce with:
`python scripts/generate_sample_logs.py --out /tmp/thirty --engines 10 --days 3 && time logtool run /tmp/thirty --pdf r.pdf`.

### Memory

| Run | Peak RSS |
|---|---|
| Sample data (6 files), pipeline + all reports | 235 MB (macOS; ~140 MB of that is library imports) |
| 30 files, CLI | 255 MB (macOS) |
| 50 MB single file, pipeline + all reports | Python-level peak 160 MB (tracemalloc); **Linux RSS is printed by CI** on every push |

Measures taken to stay inside Render's 512 MB: CSVs are read in 20 k-row chunks (raw timestamp strings never exist
for the whole file), samples are stored as float32, resampling uses a per-channel `np.bincount` mean instead of
`DataFrame.resample().mean()` (which peaked at ~6x the frame size), the Hampel filter works in 50 k-sample blocks,
and the cleaned CSV is written in slices and only built when the user asks for it. macOS reports a higher RSS than
Linux for the same run because its allocator keeps freed pages; the CI job's "Peak memory" step gives the Linux figure.

## Algorithm benchmarks: rolling z-score four ways

`logtool/benchmark.py` implements the same detector (z of each sample against the trailing window of `w` samples)
four ways and checks they agree with `np.allclose` at every size:

1. **naive**: pure-Python loop that re-sums each window
2. **pandas**: `Series.rolling(w).mean()/.var()`
3. **numpy**: cumulative sums of `x` and `x²` (data centred first to limit cancellation)
4. **streaming**: `deque` + sliding Welford update, fed chunk by chunk, as used in the pipeline (`detect.StreamingZScore`)

Window w = 50. Time is best-of-5 (`timeit`, 1 run for n ≥ 1e6); memory is the `tracemalloc` peak for a complete job
*including producing the input* (the streaming method generates/reads its input chunk by chunk). The naive method is
skipped at 1e7 (it would take ~2 min and prove nothing new).

| n | naive | pandas | numpy | streaming |
|---|---|---|---|---|
| 10,000 (time) | 0.2595 s | 0.00115 s | 0.00071 s | 0.00831 s |
| 10,000 (peak) | 0.761 MiB | 0.472 MiB | 0.774 MiB | 0.768 MiB |
| 100,000 (time) | 2.203 s | 0.00535 s | 0.00345 s | 0.05434 s |
| 100,000 (peak) | 7.681 MiB | 4.677 MiB | 7.726 MiB | 7.63 MiB |
| 1,000,000 (time) | 11.78 s | 0.08073 s | 0.04876 s | 0.8126 s |
| 1,000,000 (peak) | 76.33 MiB | 46.73 MiB | 77.25 MiB | 7.633 MiB |
| 10,000,000 (time) | skipped | 0.5971 s | 0.406 s | 5.613 s |
| 10,000,000 (peak) | skipped | 467.3 MiB | 772.5 MiB | 7.633 MiB |

All results verified equal (`np.allclose`, rtol=atol=1e-6). Apple M-series laptop, Python 3.11.

![Benchmark chart](benchmarks/results.png)

### Complexity analysis

| Method | Time | Extra memory | Notes |
|---|---|---|---|
| naive | **O(n·w)** | O(n) | every step re-reads w values; the Python interpreter is the bottleneck |
| pandas | O(n) | O(n) | running sums in Cython; needs the whole column in RAM |
| numpy cumsum | O(n) | O(n) | fastest; two n-length cumulative arrays; `E[x²]-E[x]²` can lose precision on large offsets, hence centring |
| streaming | O(n) | **O(w + chunk)** | constant memory however long the file; per-sample Python loop makes it ~10x slower than vectorised code |

The trade-off is the point: pandas/numpy win on speed when the data fits in memory, the streaming detector wins when it
does not. Its memory curve is flat (7.6 MiB at 1e5, 1e6 and 1e7 rows) while pandas and numpy grow linearly to hundreds of MiB.
The sliding Welford update (`mean += (x_new - x_old)/w`, `M2 += (x_new - x_old)(x_new - mean_new + x_old - mean_old)`)
avoids the catastrophic cancellation of naive running sums of squares.

The web app's **Benchmarks** page shows these committed results and runs a live benchmark capped at 1e5 rows.

## MATLAB / Octave parity

`matlab/` contains Octave-compatible `hampel_filter.m`, `detect_threshold_events.m` and `rolling_zscore.m`.
`scripts/make_golden.py` writes golden CSVs from the Python implementation and `matlab/test_parity.m` checks the
MATLAB outputs against them (Hampel values to 1e-9 and identical outlier flags, identical event indices, z to 1e-6).
CI runs it in Octave on every push: `cd matlab && octave --no-gui --eval test_parity`.

## Local setup

```bash
python3.11 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt && pip install -e .

pytest -q                                                 # tests
logtool run sample_data --out report.xlsx --pdf report.pdf --cleaned cleaned.csv   # CLI
streamlit run app_web/Home.py                             # web app on http://localhost:8501
python app_desktop/gui.py                                 # desktop GUI (needs Tk)
python benchmarks/run_benchmarks.py                       # regenerate benchmark CSV + chart (~3 min)
python scripts/generate_sample_logs.py --out sample_data  # regenerate sample data
```

Your own logs: name files `ENGINEID_YYYY-MM-DD.csv` (the part before the first `_` is the engine), and add any new
header spellings or units to `channels.<name>.aliases` / `convert` in a copy of `logtool/config.yaml`.

## Deploy to Render (free)

1. Push this repo to GitHub.
2. In Render: **New → Blueprint**, pick the repo. `render.yaml` creates a free Python web service with
   `pip install -r requirements.txt` and
   `streamlit run app_web/Home.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`.
3. Wait for the first build (~3-5 min), then put the URL in the "Live demo" link above.

`.streamlit/config.toml` limits uploads to 50 MB. `requirements.txt` holds only the web dependencies; PyInstaller
lives in `requirements-desktop.txt` so the web build stays small.

### Free-tier cold starts

Render's free instances sleep after ~15 minutes without traffic. The next visit wakes the service, which takes
roughly 30-60 s before the page appears. The free instance also has a fraction of a CPU, so expect processing to run
several times slower than the laptop timings above. Nothing is stored between sessions: uploads stay in memory.

## Windows desktop app

Pick an input folder, a config file (the bundled default is pre-selected) and an output folder, then **Run**. Work runs on
a background thread; a progress bar and log window show status and the Excel report opens when done (the PDF is written
next to it).

Releases are automatic: pushing a tag such as `v1.0.0` runs `.github/workflows/release.yml`, which builds
`EngineLogAutomator.exe` on `windows-latest` with `pyinstaller app_desktop/enginelog.spec` (one file, windowed, icon,
sample config bundled) and attaches it to the GitHub Release.

```bash
git tag v1.0.0 && git push origin v1.0.0
```

## CI

`.github/workflows/ci.yml` runs on every push: `ruff check`, `pytest`, a peak-memory measurement on a generated 50 MB
log (written to the job summary), and the Octave parity test.

## Future work

- Run the streaming detector with Numba or a small C extension to close the ~10x gap to vectorised code.
- Per-channel Hampel/z-score settings, and learned (per-engine) baselines instead of fixed thresholds.
- Out-of-core processing of the whole pipeline (not only z-score) for multi-GB files.
- Parquet input/output and a persistent store for trend analysis across weeks.
- Signed Windows builds and a macOS app bundle.
