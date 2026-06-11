"""CLI entry point.

Reads config from `.env`, pulls your matchlist (cached), then prints:
  - Milestone 1: a table of your last 5 matches
  - Milestone 2: win rate and average K/D grouped by map across the cache
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from src import api, analyze


MATCHLIST_SIZE = 30
COMPETITIVE_QUEUE_ID = "competitive"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
CHART_PATH = OUTPUT_DIR / "winrate_by_map.png"


def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        print(f"ERROR: {name} is not set. Copy .env.example to .env and fill it in.")
        sys.exit(1)
    return value


def _fmt_date(iso: str | None) -> str:
    if not iso:
        return "----------"
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except ValueError:
        return iso[:10]


def print_last_n(records: list[dict], n: int) -> None:
    print(f"\n=== Last {min(n, len(records))} matches ===")
    if not records:
        print("(no matches found)")
        return

    header = f"{'Date':<11} {'Map':<12} {'Agent':<10} {'K/D/A':<10} Result"
    print(header)
    print("-" * len(header))
    for r in records[:n]:
        kda = f"{r['kills']}/{r['deaths']}/{r['assists']}"
        result = "WIN " if r["won"] else "LOSS"
        score = f"({r['rounds_won']}-{r['rounds_lost']})"
        print(
            f"{_fmt_date(r['started_at']):<11} "
            f"{r['map']:<12} "
            f"{r['agent']:<10} "
            f"{kda:<10} "
            f"{result} {score}"
        )


def _print_breakdown(
    rows: list[dict], label_key: str, label_header: str, title: str
) -> None:
    print(f"\n{title}")
    if not rows:
        print("(no data)")
        return

    header = f"{label_header:<12} {'Games':>6} {'Win%':>7} {'Avg K/D':>9}"
    print(header)
    print("-" * len(header))
    for row in rows:
        print(
            f"{row[label_key]:<12} "
            f"{row['games']:>6} "
            f"{row['win_pct']:>6.1f}% "
            f"{row['avg_kd']:>9.2f}"
        )


def print_by_map(records: list[dict]) -> None:
    _print_breakdown(
        analyze.by_map(records),
        label_key="map",
        label_header="Map",
        title=f"=== By map (across {len(records)} cached matches) ===",
    )


def print_by_agent(records: list[dict]) -> None:
    _print_breakdown(
        analyze.by_agent(records),
        label_key="agent",
        label_header="Agent",
        title=f"=== By agent (across {len(records)} cached matches) ===",
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Valorant performance analyzer")
    parser.add_argument(
        "--all-modes",
        action="store_true",
        help="Include Deathmatch, TDM, Custom, etc. Default is Competitive only.",
    )
    parser.add_argument(
        "--chart",
        action="store_true",
        help=f"Also save a bar chart of win%% by map to {CHART_PATH}.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    load_dotenv()

    name = _require_env("RIOT_NAME")
    tag = _require_env("RIOT_TAG")
    region = _require_env("REGION").lower()
    platform = _require_env("PLATFORM").lower()
    _require_env("VALORANT_API_KEY")

    print(f"Looking up {name}#{tag} ({region}/{platform})...")

    try:
        account = api.get_account(name, tag)
        puuid = account.get("puuid")
        if not puuid:
            print("ERROR: account lookup succeeded but returned no puuid.")
            return 1

        matches = api.get_matchlist_paginated(
            region, platform, name, tag, total=MATCHLIST_SIZE
        )
    except api.ApiError as exc:
        print(f"ERROR: {exc}")
        return 1

    all_records = [r for r in (analyze.extract_my_stats(m, puuid) for m in matches) if r]
    all_records.sort(key=lambda r: r.get("started_at") or "", reverse=True)

    if args.all_modes:
        records = all_records
        mode_label = "all modes"
    else:
        records = [r for r in all_records if r.get("mode_id") == COMPETITIVE_QUEUE_ID]
        mode_label = "Competitive only"
        dropped = len(all_records) - len(records)
        if dropped:
            print(f"(filtered out {dropped} non-Competitive match(es); use --all-modes to include them)")

    if not records:
        print(f"No matches found for this account ({mode_label}).")
        return 0

    print_last_n(records, 5)
    print_by_map(records)
    print_by_agent(records)

    if args.chart:
        from src import chart
        rows = analyze.by_map(records)
        saved = chart.winrate_by_map(rows, CHART_PATH)
        print(f"\nSaved chart -> {saved}")

    print(
        "\nTip: verify a couple of these against your tracker.gg profile or the "
        "in-game career screen."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
