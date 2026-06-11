"""CLI entry point.

Reads config from `.env`, pulls your matchlist (cached), then prints:
  - Milestone 1: a table of your last 5 matches
  - Milestone 2: win rate and average K/D grouped by map across the cache
"""

from __future__ import annotations

import os
import sys
from datetime import datetime

from dotenv import load_dotenv

from src import api, analyze


MATCHLIST_SIZE = 10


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


def print_by_map(records: list[dict]) -> None:
    rows = analyze.by_map(records)
    print(f"\n=== By map (across {len(records)} cached matches) ===")
    if not rows:
        print("(no data)")
        return

    header = f"{'Map':<12} {'Games':>6} {'Win%':>7} {'Avg K/D':>9}"
    print(header)
    print("-" * len(header))
    for row in rows:
        print(
            f"{row['map']:<12} "
            f"{row['games']:>6} "
            f"{row['win_pct']:>6.1f}% "
            f"{row['avg_kd']:>9.2f}"
        )


def main() -> int:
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

        matches = api.get_matchlist(region, platform, name, tag, size=MATCHLIST_SIZE)
    except api.ApiError as exc:
        print(f"ERROR: {exc}")
        return 1

    records = [r for r in (analyze.extract_my_stats(m, puuid) for m in matches) if r]
    records.sort(key=lambda r: r.get("started_at") or "", reverse=True)

    if not records:
        print("No matches found for this account in the current matchlist.")
        return 0

    print_last_n(records, 5)
    print_by_map(records)

    print(
        "\nTip: verify a couple of these against your tracker.gg profile or the "
        "in-game career screen."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
