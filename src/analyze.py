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
    rounds_list = match.get("rounds") or []
    kills_list = match.get("kills") or []

    me = next((p for p in players if p.get("puuid") == puuid), None)
    if me is None:
        return None

    stats = me.get("stats") or {}
    kills = int(stats.get("kills") or 0)
    deaths = int(stats.get("deaths") or 0)
    assists = int(stats.get("assists") or 0)
    score = int(stats.get("score") or 0)
    headshots = int(stats.get("headshots") or 0)
    bodyshots = int(stats.get("bodyshots") or 0)
    legshots = int(stats.get("legshots") or 0)
    damage = stats.get("damage") or {}
    dmg_dealt = int(damage.get("dealt") or 0)
    dmg_received = int(damage.get("received") or 0)

    team_id = me.get("team_id") or me.get("team")
    my_team = next(
        (t for t in teams if (t.get("team_id") or t.get("team")) == team_id), {}
    )
    rounds = my_team.get("rounds") or {}
    rounds_won = int(rounds.get("won") or 0)
    rounds_lost = int(rounds.get("lost") or 0)
    total_rounds = rounds_won + rounds_lost
    won = bool(my_team.get("won")) if "won" in my_team else rounds_won > rounds_lost

    total_shots = headshots + bodyshots + legshots
    hs_pct = (headshots / total_shots * 100) if total_shots else 0.0
    acs = score / total_rounds if total_rounds else 0.0
    adr = dmg_dealt / total_rounds if total_rounds else 0.0

    first_bloods = _count_first_bloods(rounds_list, kills_list, puuid)

    return {
        "match_id": metadata.get("match_id"),
        "map": _safe_name(metadata.get("map"), "Unknown Map"),
        "mode": _safe_name(metadata.get("queue"), "Unknown Mode"),
        "mode_id": _safe_id(metadata.get("queue")),
        "agent": _safe_name(me.get("agent"), "Unknown Agent"),
        "agent_role": _agent_role(_safe_name(me.get("agent"))),
        "tier": _safe_name(me.get("tier"), "Unranked"),
        "kills": kills,
        "deaths": deaths,
        "assists": assists,
        "kd": kills / max(deaths, 1),
        "kda": (kills + assists) / max(deaths, 1),
        "acs": acs,
        "adr": adr,
        "hs_pct": hs_pct,
        "damage_dealt": dmg_dealt,
        "damage_received": dmg_received,
        "damage_delta": dmg_dealt - dmg_received,
        "first_bloods": first_bloods,
        "rounds_won": rounds_won,
        "rounds_lost": rounds_lost,
        "total_rounds": total_rounds,
        "won": won,
        "started_at": metadata.get("started_at"),
        "duration_ms": metadata.get("game_length_in_ms"),
    }


def _count_first_bloods(
    rounds_list: list[dict[str, Any]],
    kills_list: list[dict[str, Any]],
    puuid: str,
) -> int:
    """How many rounds the player got the very first kill of."""
    if not kills_list:
        return 0
    first_by_round: dict[int, dict[str, Any]] = {}
    for k in kills_list:
        rnd = k.get("round")
        if rnd is None:
            continue
        existing = first_by_round.get(rnd)
        if existing is None or (k.get("time_in_round_in_ms") or 0) < (
            existing.get("time_in_round_in_ms") or 0
        ):
            first_by_round[rnd] = k
    return sum(
        1
        for k in first_by_round.values()
        if (k.get("killer") or {}).get("puuid") == puuid
    )


_AGENT_ROLES: dict[str, str] = {
    "Jett": "Duelist", "Phoenix": "Duelist", "Reyna": "Duelist", "Raze": "Duelist",
    "Yoru": "Duelist", "Neon": "Duelist", "Iso": "Duelist", "Waylay": "Duelist",
    "Sage": "Sentinel", "Cypher": "Sentinel", "Killjoy": "Sentinel",
    "Chamber": "Sentinel", "Deadlock": "Sentinel", "Vyse": "Sentinel",
    "Tejo": "Initiator", "Sova": "Initiator", "Breach": "Initiator",
    "Skye": "Initiator", "KAY/O": "Initiator", "Fade": "Initiator",
    "Gekko": "Initiator",
    "Brimstone": "Controller", "Omen": "Controller", "Viper": "Controller",
    "Astra": "Controller", "Harbor": "Controller", "Clove": "Controller",
}


def _agent_role(agent: str) -> str:
    return _AGENT_ROLES.get(agent, "Unknown")


def extract_kill_events(
    match: dict[str, Any], puuid: str
) -> list[dict[str, Any]]:
    """Pull kill / death events for the given player, with raw game coords.

    Returns a list of {map, match_id, kind, x, y, weapon, opponent, round}.
    `kind` is 'kill' or 'death'. Skips events with missing coordinates.
    """
    map_name = _safe_name((match.get("metadata") or {}).get("map"), "Unknown Map")
    match_id = (match.get("metadata") or {}).get("match_id")
    events: list[dict[str, Any]] = []

    for k in match.get("kills") or []:
        loc = k.get("location") or {}
        x, y = loc.get("x"), loc.get("y")
        if x is None or y is None:
            continue
        killer = (k.get("killer") or {})
        victim = (k.get("victim") or {})
        weapon = _safe_name(k.get("weapon"), "Unknown")
        round_n = k.get("round")

        if killer.get("puuid") == puuid:
            events.append({
                "map": map_name,
                "match_id": match_id,
                "kind": "kill",
                "x": x,
                "y": y,
                "weapon": weapon,
                "opponent": f"{victim.get('name', '?')}#{victim.get('tag', '?')}",
                "round": round_n,
            })
        elif victim.get("puuid") == puuid:
            events.append({
                "map": map_name,
                "match_id": match_id,
                "kind": "death",
                "x": x,
                "y": y,
                "weapon": weapon,
                "opponent": f"{killer.get('name', '?')}#{killer.get('tag', '?')}",
                "round": round_n,
            })
    return events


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
