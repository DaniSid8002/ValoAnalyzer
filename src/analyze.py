"""Parse HenrikDev v4 match payloads and aggregate per-map stats.

The matchlist payload already contains everything we need for milestones 1 and
2: the map name, the per-player stats block, and per-team round totals. We
just pull out the record for `puuid` and reshape it into something flat.
"""

from __future__ import annotations

from typing import Any, Iterable


def _safe_name(node: Any, fallback: str = "Unknown") -> str:
    """Some fields are dicts like {'id': ..., 'name': ...}, others are strings."""
    if isinstance(node, dict):
        return node.get("name") or node.get("id") or fallback
    if isinstance(node, str) and node:
        return node
    return fallback


def _safe_id(node: Any, fallback: str = "") -> str:
    if isinstance(node, dict):
        return (node.get("id") or "").lower() or fallback
    if isinstance(node, str):
        return node.lower()
    return fallback


def extract_my_stats(match: dict[str, Any], puuid: str) -> dict[str, Any] | None:
    """Return a flat record for the given puuid, or None if not in this match."""
    metadata = match.get("metadata") or {}
    players = match.get("players") or []
    teams = match.get("teams") or []

    me = next((p for p in players if p.get("puuid") == puuid), None)
    if me is None:
        return None

    stats = me.get("stats") or {}
    kills = int(stats.get("kills") or 0)
    deaths = int(stats.get("deaths") or 0)
    assists = int(stats.get("assists") or 0)

    team_id = me.get("team_id") or me.get("team")
    my_team = next((t for t in teams if (t.get("team_id") or t.get("team")) == team_id), {})
    rounds = my_team.get("rounds") or {}
    rounds_won = int(rounds.get("won") or 0)
    rounds_lost = int(rounds.get("lost") or 0)
    won = bool(my_team.get("won")) if "won" in my_team else rounds_won > rounds_lost

    return {
        "match_id": metadata.get("match_id"),
        "map": _safe_name(metadata.get("map"), "Unknown Map"),
        "mode": _safe_name(metadata.get("queue"), "Unknown Mode"),
        "mode_id": _safe_id(metadata.get("queue")),
        "agent": _safe_name(me.get("agent"), "Unknown Agent"),
        "kills": kills,
        "deaths": deaths,
        "assists": assists,
        "rounds_won": rounds_won,
        "rounds_lost": rounds_lost,
        "won": won,
        "started_at": metadata.get("started_at"),
    }


def kd(record: dict[str, Any]) -> float:
    """K/D with deaths-of-zero treated as 1 to avoid division blow-ups."""
    return record["kills"] / max(record["deaths"], 1)


def _group(
    records: Iterable[dict[str, Any]], key: str
) -> list[dict[str, Any]]:
    """Generic aggregator: returns one row per distinct value of records[key]."""
    buckets: dict[str, dict[str, float]] = {}
    for r in records:
        bucket = buckets.setdefault(
            r[key],
            {"games": 0, "wins": 0, "kills": 0, "deaths": 0},
        )
        bucket["games"] += 1
        bucket["wins"] += 1 if r["won"] else 0
        bucket["kills"] += r["kills"]
        bucket["deaths"] += r["deaths"]

    rows = []
    for label, b in buckets.items():
        games = int(b["games"])
        wins = int(b["wins"])
        total_deaths = max(int(b["deaths"]), 1)
        rows.append(
            {
                key: label,
                "games": games,
                "win_pct": (wins / games) * 100,
                "avg_kd": b["kills"] / total_deaths,
            }
        )

    rows.sort(key=lambda row: (-row["games"], row[key]))
    return rows


def by_map(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate into one row per map."""
    return _group(records, "map")


def by_agent(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate into one row per agent."""
    return _group(records, "agent")
