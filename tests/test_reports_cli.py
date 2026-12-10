import io

import openpyxl
from conftest import ROOT
from typer.testing import CliRunner

from cli import app
from logtool import benchmark, report


def test_excel_report(result):
    buf = io.BytesIO()
    report.excel_report(result, buf)
    wb = openpyxl.load_workbook(io.BytesIO(buf.getvalue()))
    for s in ("Summary", "Events", "Data Quality", "KPIs"):
        assert s in wb.sheetnames
    assert len(wb["Summary"]._charts) == 2 and len(wb["KPIs"]._charts) == 1
    assert wb["Events"].max_row == len(result.events) + 1
    assert wb["Summary"].conditional_formatting


def test_pdf_report(result):
    data = report.pdf_report(result)
    assert data[:4] == b"%PDF" and data.count(b"/Type /Page\n") + data.count(b"/Type /Page ") >= 1 + len(result.data)


def test_cli(tmp_path):
    out, pdf, csv = tmp_path / "r.xlsx", tmp_path / "r.pdf", tmp_path / "c.csv"
    r = CliRunner().invoke(app, ["run", str(ROOT / "sample_data"), "--out", str(out), "--pdf", str(pdf),
                                 "--cleaned", str(csv)])
    assert r.exit_code == 0, r.output
    assert out.stat().st_size > 0 and pdf.stat().st_size > 0 and csv.stat().st_size > 0


def test_benchmark_methods_agree():
    assert benchmark.verify(3000, w=50)
    df = benchmark.run([2000], progress=lambda m: None)
    assert set(df["method"]) == set(benchmark.METHODS) and df["verified"].all()
