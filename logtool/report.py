"""Excel (openpyxl, native charts) and PDF (fpdf2 + matplotlib) reports."""
import io
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from fpdf import FPDF  # noqa: E402
from openpyxl.chart import BarChart, Reference  # noqa: E402
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule  # noqa: E402
from openpyxl.styles import Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

PLOT_CHANNELS = ["rpm", "coolant_temp_C", "oil_pressure_bar", "exhaust_temp_C"]
HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
RED = PatternFill("solid", fgColor="F8CBAD")
AMBER = PatternFill("solid", fgColor="FFE699")


def downsample(df: pd.DataFrame, max_points: int = 4000) -> pd.DataFrame:
    return df.iloc[:: max(1, len(df) // max_points)]


def _style(ws, df):
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
    ws.freeze_panes = "A2"
    for i, col in enumerate(df.columns, 1):
        width = max([len(str(col))] + [len(str(v)) for v in df[col].head(200)]) + 2
        ws.column_dimensions[get_column_letter(i)].width = min(width, 40)
    if len(df):
        ws.auto_filter.ref = ws.dimensions


def _col(df, name):
    return get_column_letter(df.columns.get_loc(name) + 1)


def _bar(title, ws, data_cols, n_rows, cats_col=1, anchor="A1", y_title=None):
    ch = BarChart()
    ch.title, ch.y_axis.title = title, y_title
    ch.height, ch.width = 8, 16
    for c in data_cols:
        ch.add_data(Reference(ws, min_col=c, min_row=1, max_row=n_rows + 1), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=cats_col, min_row=2, max_row=n_rows + 1))
    return ch


def excel_report(res, path_or_buf):
    k = res.kpis
    sheets = {"Summary": k, "Events": res.events, "Data Quality": res.dq_channels,
              "KPIs": res.load_hist, "Files": res.dq_files, "Gaps": res.gaps}
    with pd.ExcelWriter(path_or_buf, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
            _style(xw.sheets[name], df)

        ws = xw.sheets["Summary"]
        n = len(k)
        ws.conditional_formatting.add(f"{_col(k, 'dq_score')}2:{_col(k, 'dq_score')}{n + 1}",
                                      ColorScaleRule(start_type="num", start_value=80, start_color="F8696B",
                                                     mid_type="num", mid_value=95, mid_color="FFEB84",
                                                     end_type="num", end_value=100, end_color="63BE7B"))
        c = _col(k, "critical_events")
        ws.conditional_formatting.add(f"{c}2:{c}{n + 1}", CellIsRule(operator="greaterThan", formula=["0"], fill=RED))
        typ = [k.columns.get_loc(f"n_{t}") + 1 for t in ("high_threshold", "low_threshold", "rate_of_change",
                                                           "zscore_anomaly")]
        ch = _bar("Events per engine", ws, typ, n)
        ch.type, ch.grouping, ch.overlap = "col", "stacked", 100
        ws.add_chart(ch, f"A{n + 4}")
        ws.add_chart(_bar("Fuel per operating hour", ws, [k.columns.get_loc("fuel_lph") + 1], n,
                          y_title="L/h"), f"K{n + 4}")

        ev = res.events
        ws = xw.sheets["Events"]
        if len(ev):
            c = _col(ev, "severity")
            rng = f"{c}2:{c}{len(ev) + 1}"
            ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"critical"'], fill=RED))
            ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"warning"'], fill=AMBER))

        dq = res.dq_channels
        ws = xw.sheets["Data Quality"]
        c = _col(dq, "score")
        ws.conditional_formatting.add(f"{c}2:{c}{len(dq) + 1}",
                                      ColorScaleRule(start_type="num", start_value=80, start_color="F8696B",
                                                     end_type="num", end_value=100, end_color="63BE7B"))

        ws = xw.sheets["KPIs"]
        lh = res.load_hist
        ch = _bar("Load histogram (operating hours)", ws, range(2, lh.shape[1] + 1), len(lh), y_title="hours")
        ws.add_chart(ch, f"A{len(lh) + 4}")
        # full KPI table below the chart area
        start = len(lh) + 22
        for j, col in enumerate(k.columns, 1):
            ws.cell(start, j, col).font = Font(bold=True)
            for i, v in enumerate(k[col], 1):
                ws.cell(start + i, j, v)


def _fig_png(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110)
    plt.close(fig)
    buf.seek(0)
    return buf


def engine_figure(df, events, channels=PLOT_CHANNELS):
    d = downsample(df)
    fig, axes = plt.subplots(len(channels), 1, figsize=(10, 2.1 * len(channels)), sharex=True)
    for ax, ch in zip(axes, channels):
        ax.plot(d.index, d[ch], lw=0.6)
        ax.set_ylabel(ch, fontsize=8)
        for e in events[events["channel"] == ch].itertuples():
            ax.axvspan(e.start, e.end, color="red" if e.severity == "critical" else "orange", alpha=0.3)
        ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    return fig


def _table(pdf, df, widths):
    pdf.set_font("Helvetica", "B", 8)
    for col, w in zip(df.columns, widths):
        pdf.cell(w, 6, str(col)[:22], border=1)
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    for row in df.itertuples(index=False):
        for v, w in zip(row, widths):
            pdf.cell(w, 5, str(v)[:22], border=1)
        pdf.ln()


def pdf_report(res, path=None) -> bytes:
    pdf = FPDF(orientation="L")
    pdf.set_auto_page_break(True, 12)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "EngineLog Automator - Summary", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 6, f"Generated {datetime.now():%Y-%m-%d %H:%M}  |  {len(res.dq_files)} files  |  "
                   f"{len(res.kpis)} engines  |  {len(res.events)} events", new_x="LMARGIN", new_y="NEXT")
    cols = ["engine", "files", "operating_hours", "fuel_lph", "mean_load_pct", "events", "critical_events",
            "dq_score"]
    _table(pdf, res.kpis[cols], [30] * len(cols))
    k = res.kpis.set_index("engine")
    fig, axes = plt.subplots(1, 2, figsize=(10, 3))
    k[[c for c in k.columns if c.startswith("n_")]].plot.bar(stacked=True, ax=axes[0], title="Events by type")
    res.load_hist.set_index("engine").plot.bar(ax=axes[1], title="Load histogram (h)")
    for ax in axes:
        ax.tick_params(labelrotation=0)
        ax.legend(fontsize=7, loc="upper left", bbox_to_anchor=(1, 1))
    fig.tight_layout()
    pdf.image(_fig_png(fig), x=10, w=270)

    for engine, df in res.data.items():
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 9, f"Engine {engine}", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        row = k.loc[engine]
        pdf.multi_cell(0, 5, "   ".join(f"{c}: {row[c]}" for c in k.columns), new_x="LMARGIN", new_y="NEXT")
        ev = res.events[res.events["engine"] == engine]
        pdf.image(_fig_png(engine_figure(df, ev)), x=10, h=125)
        crit = ev[ev["severity"] != "info"][["channel", "type", "start", "duration_s", "peak", "severity"]].head(8)
        if len(crit):
            _table(pdf, crit.astype(str), [45, 35, 45, 25, 25, 25])
    data = bytes(pdf.output())
    if path:
        with open(path, "wb") as f:
            f.write(data)
    return data
