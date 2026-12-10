import copy
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import plotly.graph_objects as go  # noqa: E402
import streamlit as st  # noqa: E402
from plotly.subplots import make_subplots  # noqa: E402

from logtool import load_config, pipeline, report  # noqa: E402
from logtool.ingest import list_logs  # noqa: E402

st.set_page_config(page_title="EngineLog Automator", page_icon="🛠️", layout="wide")
st.title("EngineLog Automator")
st.caption("Clean, analyse and report raw diesel-engine / ECU logs in one pass.")

base = load_config()
cfg = copy.deepcopy(base)
with st.sidebar:
    st.header("Input")
    uploads = st.file_uploader("Upload engine CSVs (ENGINE_YYYY-MM-DD.csv)", type="csv", accept_multiple_files=True)
    use_sample = st.checkbox("Use bundled sample data", value=not uploads)
    st.header("Thresholds")
    for ch, t in cfg["thresholds"].items():
        with st.expander(ch, expanded=False):
            t["on"] = st.number_input("Trigger", value=float(t["on"]), key=f"{ch}_on")
            t["off"] = st.number_input("Clear (hysteresis)", value=float(t["off"]), key=f"{ch}_off")
            t["critical"] = st.number_input("Critical", value=float(t["critical"]), key=f"{ch}_crit")
    st.header("Cleaning / detection")
    cfg["max_interp_gap"] = f"{st.slider('Max interpolated gap (s)', 2, 120, 20, 2)}s"
    cfg["hampel"]["n_sigmas"] = st.slider("Hampel n-sigmas", 2.0, 10.0, float(base["hampel"]["n_sigmas"]), 0.5)
    cfg["zscore"]["threshold"] = st.slider("Z-score threshold", 3.0, 12.0, float(base["zscore"]["threshold"]), 0.5)
    go_btn = st.button("Run pipeline", type="primary", use_container_width=True)

if go_btn:
    sources = [(u.name, u) for u in uploads] if uploads and not use_sample else list_logs(ROOT / "sample_data")
    bar = st.progress(0.0, "Starting")
    try:
        res = pipeline.run(sources, cfg, progress=lambda f, m: bar.progress(min(f, 1.0), m))
    except Exception as e:  # bad upload -> message, not a stack trace
        st.error(f"Processing failed: {e}")
        st.stop()
    bar.empty()
    with st.spinner("Building reports"):
        xbuf = io.BytesIO()
        report.excel_report(res, xbuf)
        st.session_state.update(res=res, xlsx=xbuf.getvalue(), pdf=report.pdf_report(res), csv=None)

res = st.session_state.get("res")
if res is None:
    st.info("Pick files (or keep the sample data) and press **Run pipeline**.")
    st.stop()

# KPI cards
k = res.kpis
cols = st.columns(5)
cols[0].metric("Files", len(res.dq_files))
cols[1].metric("Operating hours", f"{k['operating_hours'].sum():.1f}")
cols[2].metric("Events", len(res.events), f"{int(k['critical_events'].sum())} critical", delta_color="inverse")
cols[3].metric("Avg fuel", f"{k['fuel_lph'].mean():.1f} L/h")
cols[4].metric("Data-quality score", f"{k['dq_score'].mean():.1f} %")

d1, d2, d3 = st.columns(3)
d1.download_button("Excel report", st.session_state["xlsx"], "enginelog_report.xlsx", use_container_width=True)
d2.download_button("PDF report", st.session_state["pdf"], "enginelog_report.pdf", use_container_width=True)
if st.session_state.get("csv") is None:
    if d3.button("Prepare cleaned CSV", use_container_width=True):  # built on demand: it is the largest output
        st.session_state["csv"] = res.cleaned_csv()
        st.rerun()
else:
    d3.download_button("Cleaned CSV", st.session_state["csv"], "cleaned.csv", use_container_width=True)

tab_kpi, tab_plot, tab_ev, tab_dq = st.tabs(["KPIs", "Charts", "Events", "Data quality"])
with tab_kpi:
    st.dataframe(k, hide_index=True, use_container_width=True)
    lh = res.load_hist.set_index("engine")
    st.plotly_chart(go.Figure([go.Bar(name=c, x=lh.index, y=lh[c]) for c in lh.columns],
                              layout=dict(title="Load histogram (operating hours)", barmode="group")),
                    use_container_width=True)

with tab_plot:
    engine = st.selectbox("Engine", list(res.data))
    chans = st.multiselect("Channels", list(cfg["channels"]), default=report.PLOT_CHANNELS)
    df = report.downsample(res.data[engine])
    ev = res.events[(res.events["engine"] == engine) & (res.events["severity"] != "info")]
    if chans:
        fig = make_subplots(rows=len(chans), cols=1, shared_xaxes=True, vertical_spacing=0.03)
        for i, ch in enumerate(chans, 1):
            fig.add_trace(go.Scattergl(x=df.index, y=df[ch], name=ch, line=dict(width=1)), row=i, col=1)
            fig.update_yaxes(title_text=ch, row=i, col=1)
            for e in ev[ev["channel"] == ch].head(100).itertuples():
                fig.add_vrect(x0=e.start, x1=e.end, row=i, col=1, line_width=0, opacity=0.3,
                              fillcolor="red" if e.severity == "critical" else "orange")
        fig.update_layout(height=230 * len(chans), showlegend=False, margin=dict(t=20, b=20))
        st.plotly_chart(fig, use_container_width=True)
    st.caption("Shaded: red = critical, orange = warning events.")

with tab_ev:
    ev = res.events
    f1, f2, f3 = st.columns(3)
    engines = f1.multiselect("Engine", sorted(ev["engine"].unique()))
    types = f2.multiselect("Type", sorted(ev["type"].unique()))
    sev = f3.multiselect("Severity", sorted(ev["severity"].unique()))
    for col, sel in (("engine", engines), ("type", types), ("severity", sev)):
        if sel:
            ev = ev[ev[col].isin(sel)]
    st.dataframe(ev, hide_index=True, use_container_width=True)

with tab_dq:
    st.subheader("Per file")
    st.dataframe(res.dq_files, hide_index=True, use_container_width=True)
    st.subheader("Per channel")
    st.dataframe(res.dq_channels.style.background_gradient(subset=["score"], cmap="RdYlGn", vmin=80, vmax=100),
                 hide_index=True, use_container_width=True)
    st.subheader("Long gaps")
    st.dataframe(res.gaps, hide_index=True, use_container_width=True)
