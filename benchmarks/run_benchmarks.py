"""Benchmark the four rolling z-score implementations and write results.csv + results.png.
Usage: python benchmarks/run_benchmarks.py [--max 10000000]"""
import argparse
import platform
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from logtool import benchmark  # noqa: E402


def plot(df, path):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for m, g in df.groupby("method", sort=False):
        axes[0].loglog(g["n"], g["seconds"], "o-", label=m)
        axes[1].loglog(g["n"], g["peak_mib"], "o-", label=m)
    axes[0].set(title="Runtime", xlabel="rows (n)", ylabel="seconds")
    axes[1].set(title="Peak memory (tracemalloc)", xlabel="rows (n)", ylabel="MiB")
    for ax in axes:
        ax.grid(True, which="both", alpha=0.3)
        ax.legend()
    fig.suptitle(f"Rolling z-score, window={df['window'].iloc[0]}")
    fig.tight_layout()
    fig.savefig(path, dpi=110)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--max", type=int, default=10_000_000)
    a = p.parse_args()
    sizes = [n for n in (10_000, 100_000, 1_000_000, 10_000_000) if n <= a.max]
    print(f"Python {platform.python_version()} on {platform.platform()}")
    df = benchmark.run(sizes)
    df.to_csv(HERE / "results.csv", index=False)
    plot(df, HERE / "results.png")
    print(df.to_string(index=False))
