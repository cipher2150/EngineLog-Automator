"""logtool run <folder> --config config.yaml --out report.xlsx [--pdf report.pdf] [--cleaned cleaned.csv]"""
import time
from pathlib import Path

import typer

from logtool import load_config, pipeline, report
from logtool.ingest import list_logs

app = typer.Typer(add_completion=False, help="EngineLog Automator: clean, analyse and report engine logs.")


@app.callback()
def main():
    """EngineLog Automator."""


@app.command()
def run(folder: Path = typer.Argument(..., exists=True, file_okay=False),
        config: Path = typer.Option(None, exists=True, dir_okay=False, help="YAML config (default: bundled)"),
        out: Path = typer.Option(Path("report.xlsx"), help="Excel report path"),
        pdf: Path = typer.Option(None, help="Also write a PDF report"),
        cleaned: Path = typer.Option(None, help="Also write the cleaned data as CSV")):
    """Process every CSV in FOLDER."""
    files = list_logs(folder)
    if not files:
        raise typer.BadParameter(f"no .csv files in {folder}")
    t0 = time.perf_counter()
    res = pipeline.run(files, load_config(config), progress=lambda f, m: typer.echo(f"[{f:4.0%}] {m}"))
    report.excel_report(res, out)
    typer.echo(f"Excel report: {out}")
    if pdf:
        report.pdf_report(res, pdf)
        typer.echo(f"PDF report:   {pdf}")
    if cleaned:
        cleaned.write_bytes(res.cleaned_csv())
        typer.echo(f"Cleaned CSV:  {cleaned}")
    typer.echo(f"{len(files)} files, {len(res.events)} events, {time.perf_counter() - t0:.1f} s")


if __name__ == "__main__":
    app()
