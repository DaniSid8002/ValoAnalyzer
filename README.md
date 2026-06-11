# Valorant Performance Analyzer

A tiny Python tool that pulls your recent Valorant matches from the
[HenrikDev API](https://docs.henrikdev.xyz/valorant.html), caches them
locally, and prints two views of your play:

- **Milestone 1** — your last 5 matches (map, agent, K/D/A, result)
- **Milestone 2** — win rate and average K/D grouped by map across your
  cached history

The cache builds up over time, so each run preserves matches the API may have
already rolled off. Past matches never change, so they're cached forever.

## 1. Get a free API key

Sign up for a HenrikDev key (the community Valorant API) and look for an
`HDEV-...` token:

- Docs: <https://docs.henrikdev.xyz/valorant.html>
- Key signup is linked from the docs (Discord-based developer flow).

The key goes in the `Authorization` header on every request. **Never commit it.**

## 2. Setup

```powershell
cd valorant-analyzer
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and fill in:

| Variable            | Example                | Notes                                             |
| ------------------- | ---------------------- | ------------------------------------------------- |
| `VALORANT_API_KEY`  | `HDEV-xxxx-xxxx-...`   | From the HenrikDev signup.                        |
| `RIOT_NAME`         | `YourName`             | The part before the `#` in your Riot ID.          |
| `RIOT_TAG`          | `NA1`                  | The part after the `#`.                           |
| `REGION`            | `na`                   | One of `na`, `eu`, `ap`, `kr`, `latam`, `br`.     |
| `PLATFORM`          | `pc`                   | One of `pc`, `console`.                           |

`.env` is gitignored — your key stays on your machine.

## 3. Run

```powershell
python -m src.main
```

You'll see something like:

```text
=== Last 5 matches ===
Date        Map          Agent      K/D/A      Result
-----------------------------------------------------
2026-06-10  Ascent       Jett       21/14/5    WIN  (13-11)
2026-06-09  Bind         Sage       8/12/9     LOSS (9-13)
...

=== By map (across 10 cached matches) ===
Map           Games    Win%   Avg K/D
-------------------------------------
Ascent            7   57.1%      1.23
Bind              4   25.0%      0.81
Haven             3   66.7%      1.45
```

## 4. Verify

Spot-check two or three matches against your **tracker.gg/valorant** profile
or the in-game career screen. If maps, agents, and scores all line up, the
data flow is good — same habit you'd use for any external API.

## Caching & rate limits

- Matchlist responses cache for **10 minutes** so re-runs don't hammer the API.
- Account lookups cache for **24 hours**.
- Match-detail responses (used by stretch goals) cache **forever**.
- If you hit HTTP 429, wait a minute. Don't loop on the API.

The cache lives in `cache/` (gitignored). Delete files in there to force a
fresh fetch.

## Project layout

```
valorant-analyzer/
├── .env.example         # template — copy to .env and fill in
├── .gitignore           # blocks .env and cache/ from git
├── requirements.txt
├── README.md
├── cache/               # auto-created; cached JSON responses
└── src/
    ├── api.py           # HenrikDev client + on-disk cache
    ├── analyze.py       # parsing + by-map aggregation
    └── main.py          # CLI entry point
```

## What's next (the remaining milestones)

3. Add a breakdown by **agent** or **time of day** — `extract_my_stats`
   already returns `agent` and `started_at`, so this is a small addition to
   `analyze.py` and `main.py`.
4. Plot one chart with `matplotlib` (bar chart of win % by map is plenty).
5. **Stretch:** kill/death heatmap drawn over a map image, using the
   coordinates available from `api.get_match_detail`.
