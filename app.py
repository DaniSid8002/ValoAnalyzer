r"""Valorant Performance Analyzer - Streamlit webapp.

Run with:
    .\.venv\Scripts\streamlit.exe run app.py

Reuses the existing api + analyze modules; this file is just the UI layer.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from src import api, analyze


COMPETITIVE_QUEUE_ID = "competitive"
DEFAULT_MATCHES = 30
CACHE_DIR = Path(__file__).resolve().parent / "cache"
REGIONS = ["na", "eu", "ap", "kr", "latam", "br"]
PLATFORMS = ["pc", "console"]
PLACEHOLDER_NAMES = {"yourname", "yourriotname", "your_name", ""}
PLACEHOLDER_TAGS = {"na1", "your_tag", ""}
MAX_RECENT_LOOKUPS = 6
RECENT_LOOKUPS_FILE = CACHE_DIR / "recent_lookups.json"


# ---------- data loading ----------------------------------------------------


@st.cache_data(show_spinner="Fetching your matches...", ttl=600)
def load_records(
    name: str, tag: str, region: str, platform: str, total: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fetch + flatten matches. Returns (records_df, kill_events_df).

    Cached for 10 minutes. Both DataFrames come from the same matchlist call.
    """
    account = api.get_account(name, tag)
    puuid = account.get("puuid")
    if not puuid:
        raise RuntimeError("Account lookup returned no puuid.")
    matches = api.get_matchlist_paginated(region, platform, name, tag, total=total)

    records = [r for r in (analyze.extract_my_stats(m, puuid) for m in matches) if r]
    df = pd.DataFrame(records)
    if not df.empty:
        df["started_at"] = pd.to_datetime(df["started_at"], errors="coerce", utc=True)
        df = df.sort_values("started_at", ascending=False).reset_index(drop=True)

    events: list[dict] = []
    for m in matches:
        events.extend(analyze.extract_kill_events(m, puuid))
    events_df = pd.DataFrame(events)
    return df, events_df


@st.cache_data(ttl=24 * 3600)
def load_map_metadata() -> dict:
    try:
        return api.get_maps_metadata()
    except api.ApiError:
        return {}


def clear_caches_for(lookup: tuple[str, str, str, str]) -> None:
    """Wipe matchlist cache for one specific player only.

    Streamlit's @cache_data doesn't expose per-arg invalidation, so we clear
    the whole in-memory cache here; the per-player precision is on disk.
    """
    load_records.clear()
    name, tag, region, platform = lookup
    pattern = f"valorant_v4_matches_{region}_{platform}_{name}_{tag}_*.json"
    for f in CACHE_DIR.glob(pattern):
        try:
            f.unlink()
        except OSError:
            pass


# ---------- UI --------------------------------------------------------------


def _is_placeholder(name: str, tag: str) -> bool:
    return name.strip().lower() in PLACEHOLDER_NAMES or tag.strip().lower() in PLACEHOLDER_TAGS


def _load_recent_from_disk() -> list[tuple[str, str, str, str]]:
    if not RECENT_LOOKUPS_FILE.exists():
        return []
    try:
        raw = json.loads(RECENT_LOOKUPS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    out: list[tuple[str, str, str, str]] = []
    for item in raw[:MAX_RECENT_LOOKUPS]:
        if isinstance(item, list) and len(item) == 4 and all(isinstance(x, str) for x in item):
            out.append(tuple(item))  # type: ignore[arg-type]
    return out


def _save_recent_to_disk(recent: list[tuple[str, str, str, str]]) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        RECENT_LOOKUPS_FILE.write_text(
            json.dumps([list(x) for x in recent], indent=2), encoding="utf-8"
        )
    except OSError:
        pass


def _ensure_recent_loaded() -> None:
    """Hydrate recent_lookups from disk once per session."""
    if "recent_lookups" not in st.session_state:
        st.session_state["recent_lookups"] = _load_recent_from_disk()


def _push_recent(lookup: tuple[str, str, str, str]) -> None:
    _ensure_recent_loaded()
    recent = st.session_state["recent_lookups"]
    recent = [x for x in recent if x != lookup]
    recent.insert(0, lookup)
    recent = recent[:MAX_RECENT_LOOKUPS]
    st.session_state["recent_lookups"] = recent
    _save_recent_to_disk(recent)


def _format_lookup(lookup: tuple[str, str, str, str]) -> str:
    name, tag, region, platform = lookup
    return f"{name}#{tag} Â· {region.upper()}/{platform.upper()}"


def render_player_section(env_defaults: dict) -> tuple[str, str, str, str] | None:
    """Render the lookup form and recent-searches list.

    Returns the active lookup, or None if nothing has been chosen yet.
    """
    _ensure_recent_loaded()
    st.sidebar.title("Player")

    active = st.session_state.get("active_lookup")
    form_defaults = active or (
        env_defaults["name"], env_defaults["tag"],
        env_defaults["region"], env_defaults["platform"],
    )

    with st.sidebar.form("lookup_form", clear_on_submit=False):
        name_in = st.text_input("Riot Name", value=form_defaults[0], placeholder="e.g. TenZ")
        tag_in = st.text_input("Riot Tag", value=form_defaults[1], placeholder="e.g. TENZ")
        col_r, col_p = st.columns(2)
        region_idx = REGIONS.index(form_defaults[2]) if form_defaults[2] in REGIONS else 0
        platform_idx = PLATFORMS.index(form_defaults[3]) if form_defaults[3] in PLATFORMS else 0
        region_in = col_r.selectbox("Region", REGIONS, index=region_idx)
        platform_in = col_p.selectbox("Platform", PLATFORMS, index=platform_idx)
        submitted = st.form_submit_button("Look up", width='stretch', type="primary")

    if submitted:
        name_clean = name_in.strip()
        tag_clean = tag_in.strip().lstrip("#")
        if not name_clean or not tag_clean:
            st.sidebar.error("Please enter both a name and a tag.")
        else:
            new_lookup = (name_clean, tag_clean, region_in, platform_in)
            st.session_state["active_lookup"] = new_lookup
            _push_recent(new_lookup)
            st.rerun()

    recent = st.session_state.get("recent_lookups", [])
    if recent:
        st.sidebar.caption("Recent")
        for lookup in recent:
            if st.sidebar.button(
                _format_lookup(lookup),
                key=f"recent_{lookup}",
                width='stretch',
            ):
                st.session_state["active_lookup"] = lookup
                _push_recent(lookup)
                st.rerun()

    active = st.session_state.get("active_lookup")
    if active:
        st.sidebar.divider()
        st.sidebar.caption(f"Showing **{_format_lookup(active)}**")
        if st.sidebar.button("Refresh data", width='stretch'):
            clear_caches_for(active)
            st.rerun()

    return active


def render_filters_section(df: pd.DataFrame) -> dict:
    st.sidebar.divider()
    st.sidebar.title("Filters")

    competitive_only = st.sidebar.toggle(
        "Competitive only", value=True,
        help="Filter out Deathmatch, TDM, Custom, etc.",
    )

    maps = sorted(df["map"].dropna().unique()) if not df.empty else []
    agents = sorted(df["agent"].dropna().unique()) if not df.empty else []

    selected_maps = st.sidebar.multiselect("Maps", maps, default=maps)
    selected_agents = st.sidebar.multiselect("Agents", agents, default=agents)

    return {
        "competitive_only": competitive_only,
        "maps": selected_maps,
        "agents": selected_agents,
    }


def apply_filters(df: pd.DataFrame, f: dict) -> pd.DataFrame:
    if df.empty:
        return df
    out = df
    if f["competitive_only"]:
        out = out[out["mode_id"] == COMPETITIVE_QUEUE_ID]
    if f["maps"]:
        out = out[out["map"].isin(f["maps"])]
    if f["agents"]:
        out = out[out["agent"].isin(f["agents"])]
    return out.reset_index(drop=True)


def render_headline_metrics(df: pd.DataFrame) -> None:
    if df.empty:
        st.info("No matches match the current filters.")
        return

    games = len(df)
    wins = int(df["won"].sum())
    win_pct = wins / games * 100
    total_k = int(df["kills"].sum())
    total_d = int(df["deaths"].sum())
    kd = total_k / max(total_d, 1)
    avg_acs = df["acs"].mean()
    avg_hs = df["hs_pct"].mean()
    avg_adr = df["adr"].mean()
    total_fb = int(df["first_bloods"].sum())

    cols = st.columns(6)
    cols[0].metric("Games", games)
    cols[1].metric("Wins / Losses", f"{wins}W - {games - wins}L", f"{win_pct:.1f}% win")
    cols[2].metric("K / D", f"{kd:.2f}", f"{total_k}/{total_d}")
    cols[3].metric("Avg ACS", f"{avg_acs:.0f}")
    cols[4].metric("Avg ADR", f"{avg_adr:.0f}")
    cols[5].metric("Headshot %", f"{avg_hs:.1f}%", f"{total_fb} first bloods")


def aggregate(df: pd.DataFrame, group_col: str) -> pd.DataFrame:
    """Group the records and compute the standard stat set used by tabs."""
    if df.empty:
        return pd.DataFrame()
    grouped = df.groupby(group_col, dropna=False).agg(
        games=("won", "size"),
        wins=("won", "sum"),
        kills=("kills", "sum"),
        deaths=("deaths", "sum"),
        assists=("assists", "sum"),
        avg_acs=("acs", "mean"),
        avg_adr=("adr", "mean"),
        avg_hs=("hs_pct", "mean"),
        first_bloods=("first_bloods", "sum"),
    )
    grouped["win_pct"] = grouped["wins"] / grouped["games"] * 100
    grouped["kd"] = grouped["kills"] / grouped["deaths"].clip(lower=1)
    grouped["kda"] = (grouped["kills"] + grouped["assists"]) / grouped["deaths"].clip(lower=1)
    return grouped.reset_index()


def _bar_with_n_labels(
    df: pd.DataFrame,
    label_col: str,
    value_col: str,
    title: str,
    yaxis_title: str,
    y_suffix: str = "",
    reference_y: float | None = None,
) -> go.Figure:
    """Bar chart sorted by value, with games-count annotations on top of each bar."""
    sorted_df = df.sort_values(value_col, ascending=False)
    fig = px.bar(
        sorted_df,
        x=label_col,
        y=value_col,
        title=title,
        text=sorted_df["games"].map(lambda g: f"n={int(g)}"),
        hover_data={
            "games": True,
            "wins": True,
            "kd": ":.2f",
            "avg_acs": ":.0f",
            "avg_hs": ":.1f",
            value_col: ":.2f",
        },
    )
    fig.update_traces(textposition="outside", cliponaxis=False)
    fig.update_layout(
        yaxis_title=yaxis_title,
        xaxis_title=None,
        showlegend=False,
        margin=dict(t=60, b=40, l=20, r=20),
        height=380,
    )
    if y_suffix:
        fig.update_yaxes(ticksuffix=y_suffix)
    if reference_y is not None:
        fig.add_hline(
            y=reference_y, line_dash="dash", line_width=1, opacity=0.4,
            annotation_text=f"{reference_y}{y_suffix}", annotation_position="right",
        )
    return fig


def render_breakdown_tab(df: pd.DataFrame, group_col: str, label: str) -> None:
    if df.empty:
        st.info("Nothing to show with the current filters.")
        return

    agg = aggregate(df, group_col)
    if agg.empty:
        st.info("Nothing to show.")
        return

    col1, col2 = st.columns(2)
    with col1:
        st.plotly_chart(
            _bar_with_n_labels(
                agg, group_col, "win_pct",
                title=f"Win % by {label.lower()}",
                yaxis_title="Win %", y_suffix="%", reference_y=50,
            ),
            width='stretch',
        )
    with col2:
        st.plotly_chart(
            _bar_with_n_labels(
                agg, group_col, "kd",
                title=f"K/D by {label.lower()}",
                yaxis_title="K/D", reference_y=1.0,
            ),
            width='stretch',
        )

    view = agg.rename(columns={
        group_col: label,
        "games": "Games", "wins": "Wins",
        "win_pct": "Win %", "kd": "K/D", "kda": "KDA",
        "avg_acs": "Avg ACS", "avg_adr": "Avg ADR", "avg_hs": "HS %",
        "first_bloods": "First Bloods",
    })[
        [label, "Games", "Wins", "Win %", "K/D", "KDA", "Avg ACS", "Avg ADR", "HS %", "First Bloods"]
    ]
    st.dataframe(
        view.style.format({
            "Win %": "{:.1f}%", "K/D": "{:.2f}", "KDA": "{:.2f}",
            "Avg ACS": "{:.0f}", "Avg ADR": "{:.0f}", "HS %": "{:.1f}%",
        }).background_gradient(subset=["Win %"], cmap="RdYlGn", vmin=0, vmax=100),
        hide_index=True, width='stretch',
    )


def render_agents_tab(df: pd.DataFrame) -> None:
    if df.empty:
        st.info("Nothing to show with the current filters.")
        return
    render_breakdown_tab(df, "agent", "Agent")
    st.divider()
    st.subheader("By role")
    render_breakdown_tab(df, "agent_role", "Role")


def render_trends_tab(df: pd.DataFrame) -> None:
    if df.empty or "started_at" not in df.columns:
        st.info("Need at least a few matches with timestamps to show trends.")
        return

    chrono = df.sort_values("started_at").reset_index(drop=True).copy()
    if chrono.empty:
        st.info("No matches.")
        return

    chrono["match_n"] = range(1, len(chrono) + 1)
    chrono["cumulative_win_pct"] = chrono["won"].expanding().mean() * 100
    window = min(5, max(2, len(chrono) // 3))
    chrono["rolling_win_pct"] = chrono["won"].rolling(window, min_periods=1).mean() * 100
    chrono["rolling_kd"] = chrono["kd"].rolling(window, min_periods=1).mean()
    chrono["rolling_acs"] = chrono["acs"].rolling(window, min_periods=1).mean()

    col1, col2 = st.columns(2)

    with col1:
        fig = go.Figure()
        fig.add_scatter(
            x=chrono["started_at"], y=chrono["rolling_win_pct"],
            mode="lines+markers", name=f"Rolling {window}-game win %",
            line=dict(width=3),
        )
        fig.add_scatter(
            x=chrono["started_at"], y=chrono["cumulative_win_pct"],
            mode="lines", name="Cumulative win %",
            line=dict(width=1, dash="dot"), opacity=0.6,
        )
        fig.add_hline(y=50, line_dash="dash", line_width=1, opacity=0.4)
        fig.update_layout(
            title=f"Win % over time (rolling {window})",
            yaxis_title="Win %", xaxis_title=None,
            yaxis=dict(range=[0, 105], ticksuffix="%"),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            margin=dict(t=70, b=40, l=20, r=20), height=380,
        )
        st.plotly_chart(fig, width='stretch')

    with col2:
        fig = go.Figure()
        fig.add_scatter(
            x=chrono["started_at"], y=chrono["kd"],
            mode="markers", name="Per-match K/D",
            marker=dict(
                size=8,
                color=chrono["won"].map({True: "#2ecc71", False: "#e74c3c"}),
                line=dict(width=0.5, color="white"),
            ),
        )
        fig.add_scatter(
            x=chrono["started_at"], y=chrono["rolling_kd"],
            mode="lines", name=f"Rolling {window}-game K/D",
            line=dict(width=3),
        )
        fig.add_hline(y=1.0, line_dash="dash", line_width=1, opacity=0.4)
        fig.update_layout(
            title="K/D over time (green=win, red=loss)",
            yaxis_title="K/D", xaxis_title=None,
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            margin=dict(t=70, b=40, l=20, r=20), height=380,
        )
        st.plotly_chart(fig, width='stretch')

    streaks = _compute_streaks(chrono["won"].tolist())
    cur_streak, longest_win, longest_loss = streaks
    cur_label = "win" if (chrono["won"].iloc[-1] and cur_streak > 0) else "loss"
    c1, c2, c3 = st.columns(3)
    c1.metric("Current streak", f"{abs(cur_streak)} {cur_label}{'s' if abs(cur_streak)!=1 else ''}")
    c2.metric("Longest win streak", longest_win)
    c3.metric("Longest loss streak", longest_loss)


def _compute_streaks(wins: list[bool]) -> tuple[int, int, int]:
    """Returns (current_streak_signed, longest_win, longest_loss).

    current is positive for wins, negative for losses.
    """
    if not wins:
        return 0, 0, 0
    longest_win = longest_loss = run = 0
    last = None
    for w in wins:
        if w == last:
            run += 1
        else:
            run = 1
            last = w
        if w and run > longest_win:
            longest_win = run
        if not w and run > longest_loss:
            longest_loss = run
    current = run if wins[-1] else -run
    return current, longest_win, longest_loss


def render_when_tab(df: pd.DataFrame) -> None:
    if df.empty or "started_at" not in df.columns:
        st.info("Need timestamped matches to compute play-time patterns.")
        return

    local = df.copy()
    local["started_local"] = local["started_at"].dt.tz_convert("America/New_York")
    local["weekday"] = local["started_local"].dt.day_name()
    local["hour"] = local["started_local"].dt.hour

    weekday_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    pivot = (
        local.groupby(["weekday", "hour"])
        .agg(games=("won", "size"), wins=("won", "sum"))
        .reset_index()
    )
    pivot["win_pct"] = pivot["wins"] / pivot["games"] * 100

    all_hours = list(range(24))
    grid = pd.DataFrame(
        [(d, h) for d in weekday_order for h in all_hours],
        columns=["weekday", "hour"],
    ).merge(pivot, on=["weekday", "hour"], how="left")

    games_matrix = grid.pivot(index="weekday", columns="hour", values="games").reindex(weekday_order)
    win_matrix = grid.pivot(index="weekday", columns="hour", values="win_pct").reindex(weekday_order)

    col1, col2 = st.columns(2)

    with col1:
        fig = go.Figure(
            data=go.Heatmap(
                z=games_matrix.values,
                x=games_matrix.columns,
                y=games_matrix.index,
                colorscale="Blues",
                colorbar=dict(title="Games"),
                hovertemplate="%{y}, %{x}:00<br>Games: %{z}<extra></extra>",
            )
        )
        fig.update_layout(
            title="When you play",
            xaxis_title="Hour of day (local)",
            yaxis_title=None,
            xaxis=dict(dtick=2),
            margin=dict(t=50, b=40, l=20, r=20), height=380,
        )
        st.plotly_chart(fig, width='stretch')

    with col2:
        fig = go.Figure(
            data=go.Heatmap(
                z=win_matrix.values,
                x=win_matrix.columns,
                y=win_matrix.index,
                colorscale="RdYlGn",
                zmin=0, zmax=100,
                colorbar=dict(title="Win %", ticksuffix="%"),
                hovertemplate="%{y}, %{x}:00<br>Win %: %{z:.0f}%<extra></extra>",
            )
        )
        fig.update_layout(
            title="Win % by day/hour",
            xaxis_title="Hour of day (local)",
            yaxis_title=None,
            xaxis=dict(dtick=2),
            margin=dict(t=50, b=40, l=20, r=20), height=380,
        )
        st.plotly_chart(fig, width='stretch')

    st.caption(
        "Empty cells = no games played at that hour. With more matches the pattern sharpens."
    )


def _project_to_minimap(
    x: float, y: float, meta: dict
) -> tuple[float, float]:
    """Apply the standard community formula to convert game coords -> [0,1]."""
    norm_x = y * meta["xMultiplier"] + meta["xScalarToAdd"]
    norm_y = x * meta["yMultiplier"] + meta["yScalarToAdd"]
    return norm_x, norm_y


def render_killmap_tab(
    events_df: pd.DataFrame, records_df: pd.DataFrame, maps_meta: dict
) -> None:
    if events_df.empty:
        st.info("No kill events found. Play some matches to populate this view.")
        return
    if not maps_meta:
        st.warning("Couldn't load map metadata from valorant-api.com - overlay unavailable.")
        return

    allowed_match_ids = (
        set(records_df["match_id"].dropna()) if not records_df.empty else None
    )
    events = events_df.copy()
    if allowed_match_ids is not None:
        events = events[events["match_id"].isin(allowed_match_ids)]
    if events.empty:
        st.info("No kill events match the current filters.")
        return

    available_maps = sorted(
        m for m in events["map"].unique() if m in maps_meta
    )
    if not available_maps:
        st.warning("No overlap between your matches and the map metadata.")
        return

    counts = events.groupby("map").size().to_dict()
    options = [f"{m}  ({counts.get(m, 0)} events)" for m in available_maps]
    pick_idx = st.selectbox(
        "Map", range(len(options)), format_func=lambda i: options[i]
    )
    chosen_map = available_maps[pick_idx]

    col_a, col_b = st.columns([2, 1])
    with col_b:
        show_kills = st.checkbox("Show kills (green)", value=True)
        show_deaths = st.checkbox("Show deaths (red)", value=True)

    meta = maps_meta[chosen_map]
    df_map = events[events["map"] == chosen_map].copy()
    df_map[["nx", "ny"]] = df_map.apply(
        lambda r: pd.Series(_project_to_minimap(r["x"], r["y"], meta)),
        axis=1,
    )

    fig = go.Figure()
    fig.add_layout_image(
        dict(
            source=meta["displayIcon"],
            xref="x", yref="y",
            x=0, y=1, sizex=1, sizey=1,
            xanchor="left", yanchor="top",
            layer="below",
            sizing="stretch",
            opacity=0.85,
        )
    )

    if show_kills:
        kills = df_map[df_map["kind"] == "kill"]
        if not kills.empty:
            fig.add_scatter(
                x=kills["nx"], y=kills["ny"],
                mode="markers",
                name=f"Kills ({len(kills)})",
                marker=dict(size=10, color="#2ecc71", line=dict(width=1, color="white"), symbol="circle"),
                customdata=kills[["weapon", "opponent", "round"]].values,
                hovertemplate=(
                    "<b>KILL</b><br>"
                    "Weapon: %{customdata[0]}<br>"
                    "Victim: %{customdata[1]}<br>"
                    "Round: %{customdata[2]}<extra></extra>"
                ),
            )

    if show_deaths:
        deaths = df_map[df_map["kind"] == "death"]
        if not deaths.empty:
            fig.add_scatter(
                x=deaths["nx"], y=deaths["ny"],
                mode="markers",
                name=f"Deaths ({len(deaths)})",
                marker=dict(size=10, color="#e74c3c", line=dict(width=1, color="white"), symbol="x"),
                customdata=deaths[["weapon", "opponent", "round"]].values,
                hovertemplate=(
                    "<b>DEATH</b><br>"
                    "Weapon: %{customdata[0]}<br>"
                    "Killer: %{customdata[1]}<br>"
                    "Round: %{customdata[2]}<extra></extra>"
                ),
            )

    fig.update_xaxes(range=[0, 1], visible=False, constrain="domain")
    fig.update_yaxes(range=[0, 1], visible=False, scaleanchor="x", scaleratio=1)
    fig.update_layout(
        title=f"{chosen_map} - kill / death locations",
        margin=dict(t=50, b=20, l=20, r=20),
        height=620,
        plot_bgcolor="black",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )

    with col_a:
        st.plotly_chart(fig, width='stretch')

    kills_n = int((df_map["kind"] == "kill").sum())
    deaths_n = int((df_map["kind"] == "death").sum())
    top_weapons = (
        df_map[df_map["kind"] == "kill"]["weapon"].value_counts().head(5)
        if kills_n else pd.Series(dtype=int)
    )
    with col_b:
        st.metric("Kills on this map", kills_n)
        st.metric("Deaths on this map", deaths_n)
        if not top_weapons.empty:
            st.write("**Top weapons (kills):**")
            for w, n in top_weapons.items():
                st.write(f"- {w}: {n}")


def render_recent_matches(df: pd.DataFrame) -> None:
    st.subheader("Recent matches")
    if df.empty:
        st.info("Nothing to show.")
        return

    view = df.head(20).assign(
        Date=df["started_at"].dt.strftime("%Y-%m-%d %H:%M") if "started_at" in df else "",
        Score=df.apply(lambda r: f"{int(r['rounds_won'])}-{int(r['rounds_lost'])}", axis=1),
        Result=df["won"].map({True: "WIN", False: "LOSS"}),
        KDA=df.apply(lambda r: f"{int(r['kills'])}/{int(r['deaths'])}/{int(r['assists'])}", axis=1),
        ACS=df["acs"].round(0).astype(int),
        ADR=df["adr"].round(0).astype(int),
        HS=df["hs_pct"].round(1).astype(str) + "%",
    )
    display_cols = ["Date", "map", "agent", "mode", "Result", "Score", "KDA", "ACS", "ADR", "HS", "first_bloods"]
    view = view[display_cols].rename(columns={
        "map": "Map", "agent": "Agent", "mode": "Mode", "first_bloods": "FB",
    })
    st.dataframe(view, hide_index=True, width='stretch')


# ---------- main ------------------------------------------------------------


def _seed_active_lookup_from_env(env_defaults: dict) -> None:
    """If env has a real (non-placeholder) Riot ID, auto-load it on first visit."""
    if "active_lookup" in st.session_state:
        return
    name, tag = env_defaults["name"], env_defaults["tag"]
    if name and tag and not _is_placeholder(name, tag):
        lookup = (name, tag, env_defaults["region"], env_defaults["platform"])
        st.session_state["active_lookup"] = lookup
        _push_recent(lookup)


def _render_empty_state() -> None:
    st.title("Valorant Performance Analyzer")
    st.markdown(
        """
        Look up any Valorant player's recent matches and see win rate, K/D, agent
        and map breakdowns, trends over time, and kill/death locations on each map.

        **Enter a Riot ID in the sidebar to begin.**

        Examples to try:
        - `TenZ#TENZ` Â· NA / PC
        - `kr1ptiK1#NA1` Â· NA / PC

        Your API key stays on the server. Players never need to log in - this only
        uses public match data, the same kind tracker.gg surfaces.
        """
    )


def _bootstrap_secrets() -> None:
    """Copy Streamlit Cloud secrets into env vars so the rest of the code
    (which reads os.environ) works identically locally and on the cloud.

    Local dev with .env keeps working unchanged - we never overwrite an
    env var that's already set.
    """
    keys = ("VALORANT_API_KEY", "RIOT_NAME", "RIOT_TAG", "REGION", "PLATFORM")
    try:
        secrets = st.secrets
    except (FileNotFoundError, OSError):
        return
    for key in keys:
        if key in os.environ:
            continue
        try:
            value = secrets.get(key) if hasattr(secrets, "get") else secrets[key]
        except (KeyError, FileNotFoundError, OSError):
            continue
        if value:
            os.environ[key] = str(value)


def main() -> None:
    st.set_page_config(
        page_title="Valorant Performance Analyzer",
        page_icon="🎯",
        layout="wide",
    )
    _bootstrap_secrets()
    load_dotenv()

    if not os.environ.get("VALORANT_API_KEY"):
        st.error(
            "Missing `VALORANT_API_KEY`. Copy `.env.example` to `.env` and paste "
            "your HenrikDev key. Riot IDs no longer need to be in `.env` - they "
            "come from the sidebar form."
        )
        return

    env_defaults = {
        "name": os.environ.get("RIOT_NAME", "").strip(),
        "tag": os.environ.get("RIOT_TAG", "").strip().lstrip("#"),
        "region": os.environ.get("REGION", "na").strip().lower(),
        "platform": os.environ.get("PLATFORM", "pc").strip().lower(),
    }
    if env_defaults["region"] not in REGIONS:
        env_defaults["region"] = "na"
    if env_defaults["platform"] not in PLATFORMS:
        env_defaults["platform"] = "pc"

    _seed_active_lookup_from_env(env_defaults)
    active = render_player_section(env_defaults)

    if not active:
        _render_empty_state()
        return

    name, tag, region, platform = active

    st.title("Valorant Performance Analyzer")
    st.caption(f"`{name}#{tag}` Â· {region.upper()} / {platform.upper()}")

    try:
        df, events_df = load_records(name, tag, region, platform, DEFAULT_MATCHES)
    except api.ApiError as exc:
        msg = str(exc)
        if "404" in msg:
            st.error(
                f"Couldn't find **{name}#{tag}** on {region.upper()}/{platform.upper()}. "
                "Double-check the spelling, region, and platform, then try again."
            )
        elif "429" in msg:
            st.warning(
                "Rate limited by HenrikDev. Wait about a minute, then click "
                "**Refresh data** in the sidebar."
            )
        else:
            st.error(f"HenrikDev API error: {exc}")
        return
    except Exception as exc:  # noqa: BLE001
        st.exception(exc)
        return

    maps_meta = load_map_metadata()
    filters = render_filters_section(df)
    filtered = apply_filters(df, filters)

    render_headline_metrics(filtered)
    st.divider()

    tab_overview, tab_maps, tab_agents, tab_trends, tab_when, tab_killmap = st.tabs(
        ["Overview", "Maps", "Agents", "Trends", "When You Play", "Kill Map"]
    )

    with tab_overview:
        render_recent_matches(filtered)

    with tab_maps:
        render_breakdown_tab(filtered, "map", "Map")

    with tab_agents:
        render_agents_tab(filtered)

    with tab_trends:
        render_trends_tab(filtered)

    with tab_when:
        render_when_tab(filtered)

    with tab_killmap:
        render_killmap_tab(events_df, filtered, maps_meta)

    st.caption(
        f"Loaded {len(df)} matches total Â· {len(filtered)} after filters Â· "
        f"Last refresh: {datetime.now().strftime('%H:%M:%S')}"
    )


if __name__ == "__main__":
    main()
