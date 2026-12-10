"""Time a full run (pipeline + Excel + PDF + cleaned CSV) and report peak process memory.
Usage: python scripts/profile_run.py <folder>"""
import io
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from logtool import load_config, pipeline, report  # noqa: E402
from logtool.ingest import list_logs  # noqa: E402


def peak_rss_mb():
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / 2**20 if sys.platform == "darwin" else r / 2**10  # bytes on macOS, KiB on Linux


if __name__ == "__main__":
    files = list_logs(sys.argv[1])
    size = sum(f.stat().st_size for f in files) / 2**20
    base = peak_rss_mb()
    t = time.perf_counter()
    res = pipeline.run(files, load_config())
    t_pipe = time.perf_counter() - t
    report.excel_report(res, io.BytesIO())
    report.pdf_report(res)
    res.cleaned_csv()
    print(f"{len(files)} files, {size:.1f} MB input, {sum(len(d) for d in res.data.values()):,} samples")
    print(f"pipeline {t_pipe:.1f} s, total with reports {time.perf_counter() - t:.1f} s")
    print(f"peak RSS {peak_rss_mb():.0f} MB (after imports: {base:.0f} MB)")
