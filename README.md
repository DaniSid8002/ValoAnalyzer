# Valorant Performance Analyzer

A Python tool that pulls your recent Valorant matches from the
[HenrikDev API](https://docs.henrikdev.xyz/valorant.html), caches them
locally, and gives you two ways to explore your performance:

- A **CLI** (`python -m src.main`) — quick tables in the terminal.
- A **Streamlit web app** (`streamlit run app.py`) — interactive dashboard
  with filters, plotly charts, trends, an hour-of-day heatmap, and a
  kill/death location overlay on each map's minimap.

Past matches never change, so the cache fills up over time and lets your
history grow beyond what the API exposes.

## 1. Get a free API key

Sign up for a HenrikDev key (the community Valorant API) and look for an
`HDEV-...` token:

- Docs: <https://docs.henrikdev.xyz/valorant.html>
- Key signup is linked from the docs (Discord-based developer flow).

The key goes in the `Authorization` header on every request. **Never commit it.**

The API key authorizes **your app** to call HenrikDev — it is not tied to any
player's Valorant account. With one key you can look up any Riot ID in the
world (the data is public, same as tracker.gg). Players never need their own
key and never log in.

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

### Web app (recommended)

```powershell
.\.venv\Scripts\streamlit.exe run app.py
```

A browser tab opens to <http://localhost:8501>. **Type any Riot ID into the
sidebar form** (Name + Tag + Region + Platform) and click **Look up**. The
app pulls public match data — no Valorant login required.

If you put your own `RIOT_NAME` / `RIOT_TAG` in `.env`, the form is
pre-filled and your account auto-loads on first visit. Otherwise the app
starts with a hello screen waiting for you to look someone up.

What you get for any player:

- **Headline metrics:** games, win %, K/D, avg ACS, avg ADR, headshot %, first bloods
- **Overview tab:** filterable recent matches table
- **Maps tab:** interactive win % + K/D bars per map, with a gradient-colored summary table
- **Agents tab:** same breakdown per agent, plus a per-role view (Duelist / Sentinel / Initiator / Controller)
- **Trends tab:** rolling and cumulative win % over time, K/D timeline colored by W/L, current and longest streaks
- **When You Play tab:** two day×hour heatmaps — one showing volume, one showing win %
- **Kill Map tab:** kills (green) and deaths (red) plotted over the actual minimap of any map they've played

Sidebar also has a **Recent searches** list (click to revisit) and a
**Refresh data** button (clears cache and re-fetches for the active player).
Filters for mode / map / agent live below.

### CLI (terminal)

```powershell
python -m src.main             # competitive only (default)
python -m src.main --all-modes # include DM / TDM / Custom
python -m src.main --chart     # also save output/winrate_by_map.png
python -m src.main --help      # all flags
```

Sample CLI output:

```text
=== Last 5 matches ===
Date        Map          Agent      K/D/A      Result
-----------------------------------------------------
2026-06-10  Ascent       Jett       21/14/5    WIN  (13-11)
2026-06-09  Bind         Sage       8/12/9     LOSS (9-13)
...

=== By map (across 30 cached matches) ===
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

- **Matchlist** responses cache for 10 minutes (3 paginated calls of 10 = up to 30 matches).
- **Account** lookups cache for 24 hours.
- **Match-detail** responses cache forever (past matches don't change).
- **Map metadata** (minimap images + transforms from valorant-api.com) caches forever.
- The Streamlit app also has its own in-memory cache; the sidebar's **Refresh data** button clears both.
- If you hit HTTP 429, wait a minute. Don't loop on the API.

The cache lives in `cache/` (gitignored). Delete files in there to force a fresh fetch.

## Project layout

```
valorant-analyzer/
├── .env.example         # template — copy to .env and fill in
├── .gitignore           # blocks .env, cache/, output/ from git
├── requirements.txt
├── README.md
├── app.py               # Streamlit web app
├── cache/               # auto-created; cached JSON responses
├── output/              # auto-created; PNG charts from --chart
└── src/
    ├── api.py           # HenrikDev + valorant-api clients with on-disk cache
    ├── analyze.py       # parsing + aggregation + kill-event extraction
    ├── chart.py         # matplotlib renderer (CLI --chart)
    └── main.py          # CLI entry point
```

## Deploying to Streamlit Cloud

Streamlit Cloud is free for public repos and gives you a shareable
`https://your-app-name.streamlit.app` URL.

1. **Push this repo to GitHub.** Make sure `.env` and `cache/` are in
   `.gitignore` (they are). Your API key must never leave your machine in
   the repo.
2. Go to <https://share.streamlit.io/> and sign in with GitHub.
3. **New app** -> point it at your repo, branch `main`, file `app.py`.
4. Open **Advanced settings -> Secrets** and paste a real version of
   `.streamlit/secrets.toml.example`:

   ```toml
   VALORANT_API_KEY = "HDEV-your-real-key"
   ```

   Leave `RIOT_NAME` / `RIOT_TAG` blank if you want every visitor to start on
   the empty-state screen and look someone up; fill them in to pin a default.
5. **Deploy.** First build takes ~2 minutes. After that, every push to `main`
   triggers a redeploy automatically.

Notes on running publicly:

- Every visitor's lookups count against **your one** HenrikDev API key. The
  10-minute matchlist cache absorbs a lot, but a popular app may hit the
  rate limit. Upgrade the HenrikDev tier if it becomes a problem.
- The `cache/` folder lives inside Streamlit Cloud's ephemeral container
  and is wiped on every redeploy. Per-user disk cache still works for the
  lifetime of one deploy.

## Possible next steps

- **Pull more history with stored matches.** HenrikDev exposes a "stored matches"
  endpoint that goes further back than your live matchlist.
- **Agent ability cast stats.** The match payload includes ability cast counts —
  could surface ult economy by agent.
- **Per-side performance (Attack vs Defense).** The rounds payload has plant info
  that lets you derive which side you were on each round.
- **Push to GitHub + GitHub Pages / Streamlit Cloud** so the dashboard lives
  somewhere you can show off (just remember: API key in repo Secrets, never in code).
