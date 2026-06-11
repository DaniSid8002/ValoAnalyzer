"""Render simple bar charts of aggregated stats to a PNG file.

Kept isolated from `analyze.py` so the aggregation code stays import-free of
matplotlib (which is heavy and only needed when actually drawing).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def winrate_by_map(rows: list[dict[str, Any]], output_path: Path) -> Path:
    """Save a bar chart of win % by map. Returns the saved path."""
    if not rows:
        raise ValueError("No rows to plot")

    sorted_rows = sorted(rows, key=lambda r: r["win_pct"], reverse=True)
    labels = [r["map"] for r in sorted_rows]
    values = [r["win_pct"] for r in sorted_rows]
    games = [r["games"] for r in sorted_rows]

    fig, ax = plt.subplots(figsize=(max(6, len(labels) * 0.9), 4.5))
    bars = ax.bar(labels, values)

    for bar, n in zip(bars, games):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 1.5,
            f"n={n}",
            ha="center",
            va="bottom",
            fontsize=9,
        )

    ax.set_ylabel("Win %")
    ax.set_ylim(0, 110)
    ax.set_title("Competitive win rate by map")
    ax.axhline(50, linestyle="--", linewidth=0.8, alpha=0.4)
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, alpha=0.25)
    plt.xticks(rotation=20, ha="right")
    plt.tight_layout()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=140)
    plt.close(fig)
    return output_path
