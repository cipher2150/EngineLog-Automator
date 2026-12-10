import streamlit as st

st.set_page_config(page_title="About", layout="wide")
st.title("About EngineLog Automator")
st.markdown("""
Manual analysis of engine test-bed and field logs (opening each CSV, fixing timestamps, eyeballing spikes,
copying numbers into a report) is slow and error-prone. EngineLog Automator does it in one pass:

1. **Ingest**: maps varying headers and units to canonical channels (`config.yaml`), parses mixed timestamp formats.
2. **Clean**: sorts, removes duplicates, resamples to a fixed grid, interpolates short gaps, flags long ones,
   removes spikes (Hampel filter) and detects stuck sensors.
3. **Detect**: threshold events with hysteresis and minimum duration, rate-of-change spikes and a streaming
   rolling z-score.
4. **Report**: per-engine KPIs, Excel workbook with native charts, PDF summary.

The same core package powers this web app, a command-line tool and a Windows desktop app.

**Hosting note:** the demo runs on Render's free tier; the first request after idle can take ~30-60 s
(cold start). Uploads are limited to 50 MB per file and are processed in memory only, never stored.
""")
