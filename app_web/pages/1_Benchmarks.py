import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import plotly.express as px  # noqa: E402
import streamlit as st  # noqa: E402

from logtool import benchmark  # noqa: E402

st.set_page_config(page_title="Benchmarks", layout="wide")
st.title("Rolling z-score: four implementations")
st.markdown("""
| Method | Time | Memory |
|---|---|---|
| naive Python loop | O(n·w) | O(n) |
| pandas `rolling` | O(n) | O(n) |
| numpy cumsum | O(n) | O(n) |
| streaming deque + sliding Welford | O(n) | **O(w + chunk)** |
""")

df = pd.read_csv(ROOT / "benchmarks" / "results.csv")
st.subheader("Committed results")
c1, c2 = st.columns(2)
c1.plotly_chart(px.line(df, x="n", y="seconds", color="method", markers=True, log_x=True, log_y=True,
                        title="Runtime"), use_container_width=True)
c2.plotly_chart(px.line(df, x="n", y="peak_mib", color="method", markers=True, log_x=True, log_y=True,
                        title="Peak memory (MiB)"), use_container_width=True)
st.dataframe(df, hide_index=True, use_container_width=True)

st.subheader("Live benchmark on this server")
n = st.select_slider("Rows", [1_000, 10_000, 100_000], value=10_000)  # capped: free-tier CPU/RAM
if st.button("Run"):
    with st.spinner("Benchmarking..."):
        live = benchmark.run([n], progress=lambda m: None)
    st.dataframe(live, hide_index=True, use_container_width=True)
    st.success("All four methods agree (np.allclose)." if live["verified"].all() else "Methods disagree!")
