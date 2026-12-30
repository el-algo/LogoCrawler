"""Crawl the same domains at several concurrency values and graph the logos found.

NOTE: this file was generated with an AI tool (Claude Code).

Usage:
    python graph_concurrency.py websites.csv
    python graph_concurrency.py --plot-only     # redraw from the saved CSV

Writes concurrency.csv (one row per run) and concurrency.png.
"""

import argparse
import asyncio
import csv
import sys
import time
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # Draw to a file; no display needed
import matplotlib.pyplot as plt

# The logocrawler package lives in <repo>/py
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "py"))
from logocrawler.logos import crawler, eprint

# 1, 10, 50, 100, then 100 by 100 until 1000
CONCURRENCY_VALUES = [1, 10, 50, *range(100, 1001, 100)]


def run_benchmark(domains: list[str], csv_path: str) -> None:
    """Crawl all domains once per concurrency value, saving each run as it ends."""
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["concurrency", "logos_found", "seconds", "statuses"])
        # Highest first: concurrency 1 is by far the slowest run, so leave it for last
        for concurrency in reversed(CONCURRENCY_VALUES):
            start = time.monotonic()
            results = asyncio.run(crawler(domains, concurrency=concurrency, verbose=False))
            seconds = time.monotonic() - start

            found = sum(1 for r in results if r.logo_url)
            statuses = Counter(r.status for r in results)
            summary = "; ".join(f"{name}={n}" for name, n in statuses.most_common())
            writer.writerow([concurrency, found, f"{seconds:.1f}", summary])
            f.flush()
            eprint(f"concurrency={concurrency}: {found} logos in {seconds:.1f} s ({summary})")


def plot(csv_path: str, png_path: str) -> None:
    """Draw logos found (Y) against concurrency (X) as a line graph."""
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = sorted(csv.DictReader(f), key=lambda row: int(row["concurrency"]))
    x = [int(row["concurrency"]) for row in rows]
    y = [int(row["logos_found"]) for row in rows]

    fig, ax = plt.subplots(figsize=(10, 5.5), facecolor="#ffffff")
    ax.set_facecolor("#ffffff")
    ax.plot(x, y, color="#257de0", linewidth=2, marker="o", markersize=8,
            markeredgecolor="#ffffff", markeredgewidth=1.5, clip_on=False)

    # Label only the best run and the last one
    for i in {y.index(max(y)), len(y) - 1}:
        ax.annotate(f"{y[i]} (c={x[i]})", (x[i], y[i]), xytext=(0, 12),
                    textcoords="offset points", ha="center", color="#191919")

    ax.set_title("Logos found by concurrency", loc="left", color="#191919", pad=16)
    ax.set_xlabel("Concurrent requests", color="#666666")
    ax.set_ylabel("Logos found", color="#666666")
    ax.set_xticks([1, *range(100, 1001, 100)])
    ax.set_xlim(-15, 1015)
    ax.set_ylim(0, max(y) * 1.15 or 1)
    ax.tick_params(colors="#666666", length=0)
    ax.grid(axis="y", color="#e7e7e7", linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#c2c2c2")

    fig.tight_layout()
    fig.savefig(png_path, dpi=150)
    eprint(f"Graph saved to {png_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Graph logos found by concurrency")
    parser.add_argument("filename", nargs="?", default="websites.csv", help="File with one domain per line")
    parser.add_argument("--csv", default="concurrency.csv", help="Where the results are saved")
    parser.add_argument("--png", default="concurrency.png", help="Where the graph is saved")
    parser.add_argument("--plot-only", action="store_true", help="Redraw from the saved CSV without crawling")
    args = parser.parse_args()

    if not args.plot_only:
        with open(args.filename, encoding="utf-8") as f:
            run_benchmark([line.strip() for line in f if line.strip()], args.csv)
    plot(args.csv, args.png)
