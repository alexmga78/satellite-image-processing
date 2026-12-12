"""Draw the architecture figure of the report and of slide 4 (B).

    python report/figures/architecture.py

writes report/figures/architecture.png. It is the figure of docs/PLAN.md,
section 2, redrawn with what was built and measured: the bucket holds 64
scenes and 16 GB, and it no longer names a Copernicus download cap, because
experiment E4 showed that the documented cap did not bind.

The figure is 7 inches wide, close to the 17 cm of text on an A4 page with
2 cm margins, so its 7 and 8 pt labels print at nearly that size.
"""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).with_name("architecture.png")

INK = "#1F1F1C"
MUTED = "#6B6B63"
LINE = "#BDBDB0"
ACCENT = "#2F7BD9"
ACCENT_FILL = "#E8F1FB"

# Every length below is in inches. Four columns; a stage on top, what it runs on below.
FIG_WIDTH, FIG_HEIGHT = 7.0, 2.19
COLUMNS = (0.0, 1.785, 3.57, 5.355)
WIDTH = 1.645
HEIGHT = 0.58
STAGE_Y, RUNS_Y = 1.46, 0.64
HARNESS_Y, HARNESS_HEIGHT = 0.02, 0.40
PAD = 0.10

STAGES = (
    ("1 · Search", "find Sentinel-2 scenes,\nwrite the manifests"),
    ("2 · Ingest (once)", "copy B04, B08, SCL,\nat most 4 streams"),
    ("3 · Process", "mask clouds, NDVI\nper window, in parallel"),
    ("4 · Analyze", "time series, maps,\nspeedup plots"),
)
RUNS_ON = (
    ("Copernicus", "open STAC catalogue\nand S3 archive"),
    ("Our bucket", "64 scenes, 16 GB,\nin the cluster's region"),
    ("Spark cluster", "1 master, 3 workers,\n8 vCPUs"),
    ("JupyterLab", "notebooks 01–04,\non the master node"),
)
HIGHLIGHT = "Our bucket"


def box(ax, x, y, width, height, title, text, highlight=False):
    ax.add_patch(
        FancyBboxPatch(
            (x, y),
            width,
            height,
            boxstyle="round,pad=0,rounding_size=0.07",
            linewidth=1.4 if highlight else 0.9,
            edgecolor=ACCENT if highlight else LINE,
            facecolor=ACCENT_FILL if highlight else "white",
        )
    )
    top = y + height
    ax.text(x + PAD, top - 0.09, title, fontsize=8, fontweight="bold", color=INK, va="top")
    ax.text(x + PAD, top - 0.25, text, fontsize=7, color=INK, va="top", linespacing=1.4)


def arrow(ax, start, end):
    ax.add_patch(
        FancyArrowPatch(
            start,
            end,
            arrowstyle="-|>",
            mutation_scale=7,
            linewidth=0.9,
            color=LINE,
            shrinkA=0,
            shrinkB=0,
        )
    )


def draw() -> None:
    fig = plt.figure(figsize=(FIG_WIDTH, FIG_HEIGHT))
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(-0.03, FIG_WIDTH + 0.03)  # a margin, so the outer box edges are not clipped
    ax.set_ylim(0, FIG_HEIGHT)
    ax.axis("off")

    ax.text(COLUMNS[0], STAGE_Y + HEIGHT + 0.035, "Stage", fontsize=7, color=MUTED)
    ax.text(COLUMNS[0], RUNS_Y + HEIGHT + 0.035, "Runs on", fontsize=7, color=MUTED)

    middle = STAGE_Y + HEIGHT / 2
    for x, (title, text) in zip(COLUMNS, STAGES, strict=True):
        box(ax, x, STAGE_Y, WIDTH, HEIGHT, title, text)
    for left, right in pairwise(COLUMNS):
        arrow(ax, (left + WIDTH + 0.015, middle), (right - 0.015, middle))

    for x, (title, text) in zip(COLUMNS, RUNS_ON, strict=True):
        box(ax, x, RUNS_Y, WIDTH, HEIGHT, title, text, highlight=title == HIGHLIGHT)
        ax.plot(
            [x + WIDTH / 2] * 2,
            [RUNS_Y + HEIGHT + 0.03, STAGE_Y - 0.03],
            color=LINE,
            linewidth=0.9,
            linestyle=(0, (2, 2)),
        )

    harness_width = COLUMNS[3] + WIDTH - COLUMNS[2]
    box(
        ax,
        COLUMNS[2],
        HARNESS_Y,
        harness_width,
        HARNESS_HEIGHT,
        "Benchmark harness",
        "repeats each run; one JSON record per run",
    )
    for x in COLUMNS[2:]:
        centre = x + WIDTH / 2
        arrow(ax, (centre, HARNESS_Y + HARNESS_HEIGHT + 0.02), (centre, RUNS_Y - 0.02))

    fig.savefig(OUT, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    draw()
