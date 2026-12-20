"""Plotly chart of a single ORB setup: candlesticks, the opening range
box, and the breakout marker, on a New York local-time x-axis (the raw
UTC timestamps aren't how a NY-session trader thinks about the day)."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go

from nqlab.config import SessionConfig
from nqlab.setups.orb import SESSIONS_YAML, load_price_data


def plot_orb_session(
    setups: pd.DataFrame, session_date, anchor: str, fades: pd.DataFrame | None = None
) -> go.Figure:
    row = setups[
        (setups["session_date"] == session_date) & (setups["anchor"] == anchor)
    ].iloc[0]

    fade_row = None
    if fades is not None:
        match = fades[(fades["session_date"] == session_date) & (fades["anchor"] == anchor)]
        if not match.empty:
            fade_row = match.iloc[0]

    cfg = SessionConfig.from_yaml(SESSIONS_YAML)
    tz = cfg.tz

    df = load_price_data()
    plot_start = row["or_start"] - timedelta(minutes=30)
    last_event = row["breakout_ts"] if pd.notna(row["breakout_ts"]) else row["or_end"]
    if fade_row is not None and pd.notna(fade_row["fade_ts"]):
        last_event = fade_row["fade_ts"]
    plot_end = last_event + timedelta(minutes=30)
    window = df.loc[plot_start:plot_end].copy()
    window.index = window.index.tz_convert(tz)

    fig = go.Figure()
    fig.add_trace(
        go.Candlestick(
            x=window.index,
            open=window["open"],
            high=window["high"],
            low=window["low"],
            close=window["close"],
            name=row["front_contract"],
        )
    )

    fig.add_vrect(
        x0=row["or_start"].tz_convert(tz),
        x1=row["or_end"].tz_convert(tz),
        fillcolor="gray",
        opacity=0.2,
        line_width=0,
        annotation_text="opening range",
        annotation_position="top left",
    )
    fig.add_hline(y=row["or_high"], line_dash="dash", line_color="gray")
    fig.add_hline(y=row["or_low"], line_dash="dash", line_color="gray")

    if pd.notna(row["breakout_ts"]):
        color = "green" if row["breakout_direction"] == "long" else "red"
        fig.add_trace(
            go.Scatter(
                x=[row["breakout_ts"].tz_convert(tz)],
                y=[row["breakout_price"]],
                mode="markers",
                marker=dict(symbol="star", size=16, color=color),
                name=f"breakout ({row['breakout_direction']})",
            )
        )
        subtitle = f"{row['breakout_direction']} breakout @ {row['breakout_price']}"
    else:
        subtitle = "no breakout"

    if fade_row is not None and pd.notna(fade_row["fade_ts"]):
        color = "green" if fade_row["fade_direction"] == "long" else "red"
        fig.add_trace(
            go.Scatter(
                x=[fade_row["fade_ts"].tz_convert(tz)],
                y=[fade_row["fade_price"]],
                mode="markers",
                marker=dict(symbol="x", size=14, color=color, line=dict(width=2)),
                name=f"fade ({fade_row['fade_direction']})",
            )
        )
        subtitle += f" -> faded {fade_row['fade_direction']} @ {fade_row['fade_price']}"
    elif fade_row is not None:
        subtitle += " -> no fade"

    fig.update_layout(
        title=f"{session_date} — {anchor} ORB — {row['front_contract']} — {subtitle}",
        xaxis_title="time (America/New_York)",
        yaxis_title="price",
        xaxis_rangeslider_visible=False,
        template="plotly_white",
    )
    return fig
