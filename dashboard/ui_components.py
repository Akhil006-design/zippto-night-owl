"""Reusable UI components, luxury navy/violet/white theme styling, and Plotly helpers."""
from __future__ import annotations

import html
import plotly.graph_objects as go
import streamlit as st

PALETTE = {
    "night": "#7C3AED",     # Rich Violet
    "day": "#1D4ED8",       # Deep Royal Blue
    "purple": "#9333EA",    # Accent Purple
    "cyan": "#06B6D4",      # Controlled Cyan
    "emerald": "#10B981",   # Positive
    "rose": "#E11D48",      # Negative
    "amber": "#D97706",     # Warning
    "slate": "#64748B",     # Neutral
}


def format_inr(value: float, decimals: int = 2) -> str:
    """Format a numeric value as Indian Rupees (₹)."""
    sign = "-" if value < 0 else ""
    return f"{sign}₹{abs(value):,.{decimals}f}"


def inject_theme_css(theme: str = "Dark", density: str = "Comfortable") -> None:
    """Inject responsive CSS for Dark (Deep Navy) and Light (Premium White) themes."""
    is_dark = theme == "Dark"
    pad_top = "1.0rem" if density == "Compact" else "1.6rem"
    card_pad = "0.85rem 1.0rem" if density == "Compact" else "1.2rem 1.35rem"

    bg = (
        "radial-gradient(circle at 10% 0%, rgba(124, 58, 237, 0.14), transparent 38%), "
        "radial-gradient(circle at 90% 5%, rgba(29, 78, 216, 0.14), transparent 38%), #090D1A"
        if is_dark
        else "radial-gradient(circle at 10% 0%, rgba(124, 58, 237, 0.05), transparent 40%), #F8FAFC"
    )
    sidebar_bg = "#0E1528" if is_dark else "#FFFFFF"
    text_main = "#F8FAFC" if is_dark else "#0F172A"
    text_sub = "#CBD5E1" if is_dark else "#475569"
    text_muted = "#94A3B8" if is_dark else "#64748B"
    card_bg = "rgba(15, 23, 42, 0.90)" if is_dark else "#FFFFFF"
    card_border = "rgba(148, 163, 184, 0.18)" if is_dark else "rgba(15, 23, 42, 0.09)"
    hero_bg = (
        "linear-gradient(135deg, #0F172A 0%, #1E1B4B 55%, #312E81 100%)"
        if is_dark
        else "linear-gradient(135deg, #FFFFFF 0%, #EEF2FF 60%, #F5F3FF 100%)"
    )
    pill_bg = "rgba(124, 58, 237, 0.16)" if is_dark else "rgba(124, 58, 237, 0.09)"
    pill_text = "#DDD6FE" if is_dark else "#5B21B6"

    st.markdown(
        f"""
        <style>
        .stApp {{
            background: {bg};
            color: {text_main};
        }}
        [data-testid="stSidebar"] {{
            background: {sidebar_bg};
            border-right: 1px solid {card_border};
        }}
        .block-container {{
            padding-top: {pad_top};
            padding-bottom: 2.5rem;
            max-width: 1440px;
            animation: fadeSlideIn 0.28s ease-out;
        }}
        @keyframes fadeSlideIn {{
            from {{ opacity: 0; transform: translateY(6px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}
        div[data-testid="stVerticalBlock"]:has(> div.top-nav-anchor) {{
            position: sticky;
            top: 0;
            z-index: 999;
            background: {"rgba(9, 13, 26, 0.88)" if is_dark else "rgba(248, 250, 252, 0.90)"};
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            border-bottom: 1px solid {card_border};
            padding: 0.55rem 0.75rem;
            margin: -0.75rem -0.5rem 1.0rem -0.5rem;
            border-radius: 0 0 14px 14px;
            box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
        }}
        .brand-lockup {{
            display: flex;
            align-items: center;
            gap: 0.45rem;
            font-weight: 800;
            font-size: 0.96rem;
            color: {text_main};
            letter-spacing: -0.01em;
            white-space: nowrap;
            padding-top: 0.35rem;
        }}
        .brand-sub {{
            font-size: 0.68rem;
            font-weight: 700;
            color: {pill_text};
            background: {pill_bg};
            padding: 0.12rem 0.45rem;
            border-radius: 999px;
        }}
        .top-nav-anchor + div div[data-testid="stButton"] button {{
            transition: transform 0.15s ease, border-color 0.15s ease, background-color 0.15s ease;
        }}
        .top-nav-anchor + div div[data-testid="stButton"] button:hover {{
            transform: translateY(-1px);
            border-color: rgba(124, 58, 237, 0.65);
        }}
        .hero-banner {{
            background: {hero_bg};
            border: 1px solid rgba(124, 58, 237, 0.28);
            border-radius: 18px;
            padding: 1.6rem 1.8rem;
            margin-bottom: 1.05rem;
            box-shadow: 0 14px 32px rgba(15, 23, 42, 0.14);
        }}
        .hero-badge {{
            display: inline-block;
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.09em;
            text-transform: uppercase;
            color: {pill_text};
            background: {pill_bg};
            border: 1px solid rgba(124, 58, 237, 0.30);
            border-radius: 999px;
            padding: 0.22rem 0.75rem;
            margin-bottom: 0.6rem;
        }}
        .hero-title {{
            font-size: 1.95rem;
            font-weight: 800;
            margin: 0;
            color: {text_main};
            letter-spacing: -0.02em;
        }}
        .hero-subtitle {{
            margin: 0.45rem 0 0 0;
            font-size: 0.98rem;
            color: {text_sub};
            line-height: 1.55;
            max-width: 820px;
        }}
        .kpi-card, .dest-card, .pkg-card {{
            background: {card_bg};
            border: 1px solid {card_border};
            border-radius: 16px;
            padding: {card_pad};
            box-shadow: 0 8px 22px rgba(15, 23, 42, 0.10);
            transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
            height: 100%;
        }}
        .kpi-card:hover, .dest-card:hover, .pkg-card:hover {{
            transform: translateY(-3px);
            border-color: rgba(124, 58, 237, 0.50);
            box-shadow: 0 12px 28px rgba(124, 58, 237, 0.14);
        }}
        .kpi-header {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 0.76rem;
            font-weight: 600;
            color: {text_muted};
            text-transform: uppercase;
            letter-spacing: 0.05em;
            margin-bottom: 0.42rem;
        }}
        .kpi-value {{
            font-size: 1.52rem;
            font-weight: 800;
            color: {text_main};
            line-height: 1.2;
            margin-bottom: 0.25rem;
        }}
        .kpi-delta {{
            font-size: 0.82rem;
            font-weight: 600;
            margin-bottom: 0.22rem;
        }}
        .kpi-caption {{
            font-size: 0.76rem;
            color: {text_muted};
            line-height: 1.38;
        }}
        .dest-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 0.65rem;
        }}
        .dest-title {{
            font-size: 1.15rem;
            font-weight: 800;
            color: {text_main};
        }}
        .status-badge {{
            font-size: 0.72rem;
            font-weight: 700;
            padding: 0.18rem 0.6rem;
            border-radius: 999px;
        }}
        .dest-grid {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 0.45rem 0.75rem;
            font-size: 0.82rem;
            color: {text_sub};
        }}
        .dest-metric-label {{
            font-size: 0.72rem;
            color: {text_muted};
            display: block;
        }}
        .dest-metric-val {{
            font-weight: 700;
            color: {text_main};
        }}
        .insight-card {{
            background: {card_bg};
            border: 1px solid {card_border};
            border-left-width: 4px;
            border-radius: 14px;
            padding: 1.05rem 1.25rem;
            margin: 0.55rem 0 1.0rem 0;
            box-shadow: 0 6px 18px rgba(15, 23, 42, 0.08);
        }}
        .insight-title {{
            font-size: 0.96rem;
            font-weight: 700;
            margin-bottom: 0.35rem;
            color: {text_main};
        }}
        .insight-body {{
            font-size: 0.88rem;
            color: {text_sub};
            line-height: 1.52;
            margin: 0;
        }}
        .filter-bar {{
            display: flex;
            flex-wrap: wrap;
            gap: 0.45rem;
            margin-bottom: 0.95rem;
            align-items: center;
        }}
        .filter-pill {{
            background: {pill_bg};
            border: 1px solid rgba(124, 58, 237, 0.25);
            color: {pill_text};
            border-radius: 999px;
            padding: 0.22rem 0.7rem;
            font-size: 0.76rem;
            font-weight: 600;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(
    title: str,
    value: str,
    delta: str,
    caption: str,
    icon: str,
    tooltip: str,
    accent: str = "#7C3AED",
) -> None:
    """Render a styled SaaS KPI card with native hover tooltip."""
    st.markdown(
        f"""
        <div class="kpi-card" title="{html.escape(tooltip)}">
            <div class="kpi-header">
                <span>{html.escape(title)}</span>
                <span>{icon}</span>
            </div>
            <div class="kpi-value">{html.escape(value)}</div>
            <div class="kpi-delta" style="color: {accent};">{html.escape(delta)}</div>
            <div class="kpi-caption">{html.escape(caption)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_city_destination_card(
    city: str,
    night_orders: int,
    night_cm_order: float,
    aov: float,
    on_time_pct: float,
    refund_rate_pct: float,
) -> None:
    """Render a destination-style city performance card."""
    if night_cm_order >= -10:
        badge_text = "Near Breakeven"
        badge_style = "background: rgba(16,185,129,0.16); color: #10B981;"
    elif night_cm_order >= -30:
        badge_text = "Moderate Loss"
        badge_style = "background: rgba(217,119,6,0.16); color: #F59E0B;"
    else:
        badge_text = "High Loss Focus"
        badge_style = "background: rgba(225,29,72,0.16); color: #F43F5E;"

    st.markdown(
        f"""
        <div class="dest-card">
            <div class="dest-header">
                <span class="dest-title">📍 {html.escape(city)}</span>
                <span class="status-badge" style="{badge_style}">{badge_text}</span>
            </div>
            <div class="dest-grid">
                <div><span class="dest-metric-label">Night Orders</span><span class="dest-metric-val">{night_orders:,}</span></div>
                <div><span class="dest-metric-label">Night CM / Order</span><span class="dest-metric-val">{format_inr(night_cm_order)}</span></div>
                <div><span class="dest-metric-label">Average Order Value</span><span class="dest-metric-val">{format_inr(aov)}</span></div>
                <div><span class="dest-metric-label">On-Time Delivery</span><span class="dest-metric-val">{on_time_pct:.2f}%</span></div>
                <div><span class="dest-metric-label">Refund Rate</span><span class="dest-metric-val">{refund_rate_pct:.2f}%</span></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_insight_card(title: str, body_html: str, accent: str = "#7C3AED") -> None:
    """Render a contextual insight card."""
    st.markdown(
        f"""
        <div class="insight-card" style="border-left-color: {accent};">
            <div class="insight-title">{html.escape(title)}</div>
            <p class="insight-body">{body_html}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def style_plotly(fig: go.Figure, theme: str = "Dark", height: int = 380) -> go.Figure:
    """Apply consistent theme-aware Plotly styling."""
    is_dark = theme == "Dark"
    fig.update_layout(
        template="plotly_dark" if is_dark else "plotly_white",
        paper_bgcolor="rgba(15, 23, 42, 0.72)" if is_dark else "rgba(255, 255, 255, 0.98)",
        plot_bgcolor="rgba(9, 13, 26, 0.55)" if is_dark else "rgba(248, 250, 252, 0.98)",
        height=height,
        margin=dict(l=20, r=20, t=52, b=20),
        font=dict(
            family="Inter, Segoe UI, sans-serif",
            color="#E2E8F0" if is_dark else "#1E293B",
            size=12,
        ),
        title=dict(font=dict(size=15, color="#F8FAFC" if is_dark else "#0F172A")),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, bgcolor="rgba(0,0,0,0)"),
        xaxis=dict(gridcolor="rgba(148, 163, 184, 0.14)"),
        yaxis=dict(gridcolor="rgba(148, 163, 184, 0.14)"),
    )
    return fig


def try_export_png(fig: go.Figure) -> bytes | None:
    """Attempt PNG export via kaleido if installed; return None cleanly if unavailable."""
    try:
        return fig.to_image(format="png", scale=2)
    except Exception:
        return None
