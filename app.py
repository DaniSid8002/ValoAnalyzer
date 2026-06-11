r"""Valorant Performance Analyzer — Streamlit webapp.

Run with:
    .\.venv\Scripts\streamlit.exe run app.py

Reuses the existing api + analyze modules; this file is just the UI layer.
"""

from __future__ import annotations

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


# ---------- data loading ----------------------------------------------------


@st.cache_data(show_spinner="Fetching your matches…", ttl=600)
def load_records(
    name: str, tag: str, region: str, platform: str, total: int
) -> pd.DataFrame:
    """Fetch + flatten matches into a DataFrame. Cached for 10 minutes."""
    account = api.get_account(name, tag)
    puuid = account.get("puuid")
    if not puuid:
        raise RuntimeError("Account lookup returned no puuid.")
    matches = api.get_matchlist_paginated(region, platform, name, tag, total=total)
    records = [
        r for r in (analyze.extract_my_stats(m, puuid) for m in matches) if r
    ]
    df = pd.DataFrame(records)
    if not df.empty:
        df["started_at"] = pd.to_datetime(df["started_at"], errors="coerce", utc=True)
        df = df.sort_values("started_at", ascending=False).reset_index(drop=True)
    return df


def clear_caches() -> None:
    """Wipe the in-memory Streamlit cache AND the on-disk matchlist files."""
    load_records.clear()
    for f in CACHE_DIR.glob("valorant_v4_matches_*.json"):
        try:
            f.unlink()
        except OSError:
            pass


# ---------- UI --------------------------------------------------------------


def render_sidebar(df: pd.DataFrame, defaults: dict) -> dict:
    st.sidebar.title("Filters")
    st.sidebar.caption(f"**{defaults['name']}#{defaults['tag']}** · {defaults['region'].upper()}/{defaults['platform'].upper()}")

    if st.sidebar.button("Refresh data", use_container_width=True):
        clear_caches()
        st.rerun()

    st.sidebar.divider()

    competitive_only = st.sidebar.toggle(
        "Competitive only", value=True, help="Filter out Deathmatch, TDM, Custom, etc."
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
    cols[1].metric("Wins / Losses", f"{wins}W – {games - wins}L", f"{win_pct:.1f}% win")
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
            use_container_width=True,
        )
    with col2:
        st.plotly_chart(
            _bar_with_n_labels(
                agg, group_col, "kd",
                title=f"K/D by {label.lower()}",
                yaxis_title="K/D", reference_y=1.0,
            ),
            use_container_width=True,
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
        hide_index=True, use_container_width=True,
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
        st.plotly_chart(fig, use_container_width=True)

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
        st.plotly_chart(fig, use_container_width=True)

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
        st.plotly_chart(fig, use_container_width=True)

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
        st.plotly_chart(fig, use_container_width=True)

    st.caption(
        "Empty cells = no games played at that hour. With more matches the pattern sharpens."
    )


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
    st.dataframe(view, hide_index=True, use_container_width=True)


# ---------- main ------------------------------------------------------------


def main() -> None:
    st.set_page_config(
        page_title="Valorant Performance Analyzer",
        page_icon="🎯",
        layout="wide",
    )
    load_dotenv()

    name = os.environ.get("RIOT_NAME", "").strip()
    tag = os.environ.get("RIOT_TAG", "").strip()
    region = os.environ.get("REGION", "na").strip().lower()
    platform = os.environ.get("PLATFORM", "pc").strip().lower()

    if not (name and tag and os.environ.get("VALORANT_API_KEY")):
        st.error(
            "Missing config. Copy `.env.example` to `.env` and fill in "
            "`VALORANT_API_KEY`, `RIOT_NAME`, `RIOT_TAG`, `REGION`, `PLATFORM`."
        )
        return

    st.title("Valorant Performance Analyzer")
    st.caption(f"`{name}#{tag}` · {region.upper()} / {platform.upper()}")

    try:
        df = load_records(name, tag, region, platform, DEFAULT_MATCHES)
    except api.ApiError as exc:
        st.error(f"HenrikDev API error: {exc}")
        return
    except Exception as exc:  # noqa: BLE001
        st.exception(exc)
        return

    filters = render_sidebar(df, {"name": name, "tag": tag, "region": region, "platform": platform})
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
        st.info("Kill Map tab coming in the next commit.")

    st.caption(
        f"Loaded {len(df)} matches total · {len(filtered)} after filters · "
        f"Last refresh: {datetime.now().strftime('%H:%M:%S')}"
    )


if __name__ == "__main__":
    main()
