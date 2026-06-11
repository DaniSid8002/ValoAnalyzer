"""Thin HenrikDev Valorant API client with on-disk caching.

Matchlist responses use a short TTL so re-running the CLI doesn't hammer the
API. Match-detail responses are cached forever - past matches never change,
which is what lets the local history grow beyond what the API exposes.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

import requests

BASE_URL = "https://api.henrikdev.xyz"
VALORANT_API_BASE = "https://valorant-api.com"
CACHE_DIR = Path(__file__).resolve().parent.parent / "cache"

ACCOUNT_TTL = 24 * 60 * 60
MATCHLIST_TTL = 10 * 60
MATCH_DETAIL_TTL: int | None = None


class ApiError(RuntimeError):
    pass


def _slugify(path: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", path.strip("/"))
    return cleaned.strip("_") or "root"


def _cache_path(path: str) -> Path:
    return CACHE_DIR / f"{_slugify(path)}.json"


def _is_fresh(file: Path, ttl_seconds: int | None) -> bool:
    if ttl_seconds is None:
        return True
    age = time.time() - file.stat().st_mtime
    return age < ttl_seconds


def _get(path: str, ttl_seconds: int | None) -> dict[str, Any]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = _cache_path(path)

    if cache_file.exists() and _is_fresh(cache_file, ttl_seconds):
        return json.loads(cache_file.read_text(encoding="utf-8"))

    api_key = os.environ.get("VALORANT_API_KEY")
    if not api_key:
        raise ApiError(
            "VALORANT_API_KEY is not set. Copy .env.example to .env and fill it in."
        )

    url = f"{BASE_URL}{path}"
    try:
        resp = requests.get(
            url,
            headers={"Authorization": api_key},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise ApiError(f"Network error calling {path}: {exc}") from exc

    if resp.status_code == 429:
        raise ApiError(
            "Rate limited by HenrikDev (HTTP 429). Wait a minute and try again."
        )
    if resp.status_code >= 400:
        raise ApiError(
            f"HenrikDev returned HTTP {resp.status_code} for {path}: {resp.text[:200]}"
        )

    data = resp.json()
    cache_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def get_account(name: str, tag: str) -> dict[str, Any]:
    """Resolve a Riot ID to account data (puuid, region, level, ...)."""
    path = f"/valorant/v2/account/{name}/{tag}"
    payload = _get(path, ttl_seconds=ACCOUNT_TTL)
    return payload.get("data", payload)


PAGE_SIZE = 10


def get_matchlist(
    region: str,
    platform: str,
    name: str,
    tag: str,
    size: int = PAGE_SIZE,
) -> list[dict[str, Any]]:
    """Fetch a single page of matches (up to 10 from the v4 API)."""
    path = (
        f"/valorant/v4/matches/{region}/{platform}/{name}/{tag}"
        f"?size={size}"
    )
    payload = _get(path, ttl_seconds=MATCHLIST_TTL)
    return payload.get("data", []) or []


def get_matchlist_paginated(
    region: str,
    platform: str,
    name: str,
    tag: str,
    total: int = 30,
) -> list[dict[str, Any]]:
    """Page through the v4 matchlist (which caps at 10 per call) up to `total`.

    De-dupes by match_id so retries / overlapping windows don't double-count.
    Stops early if a page is empty (you've hit the end of available history).
    """
    matches: list[dict[str, Any]] = []
    seen: set[str] = set()
    for start in range(0, total, PAGE_SIZE):
        page_size = min(PAGE_SIZE, total - start)
        path = (
            f"/valorant/v4/matches/{region}/{platform}/{name}/{tag}"
            f"?size={page_size}&start={start}"
        )
        payload = _get(path, ttl_seconds=MATCHLIST_TTL)
        page = payload.get("data", []) or []
        if not page:
            break
        for m in page:
            mid = (m.get("metadata") or {}).get("match_id")
            if mid and mid not in seen:
                seen.add(mid)
                matches.append(m)
    return matches


def get_match_detail(region: str, match_id: str) -> dict[str, Any]:
    """Fetch full detail for a single match (kept around for stretch goals)."""
    path = f"/valorant/v4/match/{region}/{match_id}"
    payload = _get(path, ttl_seconds=MATCH_DETAIL_TTL)
    return payload.get("data", payload)


def get_maps_metadata() -> dict[str, dict[str, Any]]:
    """Fetch static map metadata (minimap URLs, coord transforms) from
    valorant-api.com. Cached on disk forever - this is static game data.

    Returns a dict keyed by display name (e.g. "Ascent", "Breeze").
    """
    cache_file = CACHE_DIR / "valorant_api_maps.json"
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    try:
        resp = requests.get(f"{VALORANT_API_BASE}/v1/maps", timeout=15)
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise ApiError(f"Failed to fetch map metadata: {exc}") from exc

    data = resp.json().get("data", []) or []
    by_name: dict[str, dict[str, Any]] = {}
    for m in data:
        name = m.get("displayName")
        if not name:
            continue
        by_name[name] = {
            "uuid": m.get("uuid"),
            "displayName": name,
            "displayIcon": m.get("displayIcon"),
            "xMultiplier": m.get("xMultiplier"),
            "yMultiplier": m.get("yMultiplier"),
            "xScalarToAdd": m.get("xScalarToAdd"),
            "yScalarToAdd": m.get("yScalarToAdd"),
        }
    cache_file.write_text(json.dumps(by_name, indent=2), encoding="utf-8")
    return by_name
