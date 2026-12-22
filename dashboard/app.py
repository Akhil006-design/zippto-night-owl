"""Zippto Night Owl – Night Delivery Intelligence Platform (Streamlit App)."""
from __future__ import annotations


import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import datetime as dt
import html
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.data_service import (
    DAY_ORDER,
    LAUNCH_DATE,
    REPORTS_DIR,
    apply_filters,
    compute_city_scorecard,
    compute_command_center_metrics,
    generate_command_center_alerts_and_insights,
    load_dashboard_data,
)
from dashboard.location_directory import (
    build_map_subset,
    filter_directory,
    find_nearby_cities,
    format_location_profile,
    get_country_overview,
    get_popular_labels,
    load_location_directory,
    paginate_directory,
)
from dashboard.night_operations import compute_night_operations_metrics, load_cancelled_orders
from dashboard.demand_forecast import render_demand_forecast_page
from dashboard.profitability_simulator import (
    build_night_baseline,
    compute_break_even_curve,
    compute_sensitivity_analysis,
    simulate_scenario,
)
from dashboard.ui_components import (
    PALETTE,
    format_inr,
    inject_theme_css,
    render_city_destination_card,
    render_insight_card,
    render_kpi_card,
    style_plotly,
    try_export_png,
)

st.set_page_config(
    page_title="Zippto Night Owl · Night Delivery Intelligence",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

TOP_NAV_ITEMS = [
    ("Home", "🏠"),
    ("Executive Overview", "📊"),
    ("City Explorer", "🏙️"),
    ("Night Analysis", "🌙"),
    ("Unit Economics", "💰"),
    ("Experiments", "🧪"),
    ("Global Explorer", "🌍"),
    ("Demand Forecast", "Forecast"),
    ("Reports", "📥"),
]

SECONDARY_PAGES = ["Business Opportunities", "Business Questions", "Settings & Help"]
PAGES = [name for name, _ in TOP_NAV_ITEMS] + SECONDARY_PAGES

PAGE_DESCRIPTIONS = {
    "Home": "Understand Your Night Delivery Business — executive highlights, smart search, and analytics packages.",
    "Executive Overview": "High-level KPI scorecard, profitability takeaways, and reactive filter slice metrics.",
    "City Explorer": "Destination-style Zippto city cards, side-by-side comparisons, rankings, and city profiles.",
    "Night Analysis": "Explore Night (00:00–04:00 IST) vs Day order trends and city-level night volume.",
    "Unit Economics": "Break down net revenue, rider payouts, packaging, and fixed night store overhead.",
    "Experiments": "Evaluate the free-delivery test, 95% confidence interval, and Week 1–8 decay.",
    "Global Explorer": "Interactive worldwide GeoNames map (34,183 cities, 244 countries), nearby discovery, and country overviews.",
    "Demand Forecast": "Historical night demand forecasting, model validation, and rider capacity planning.",
    "Reports": "Professional report centre for CSV/JSON/MD downloads, chart exports, and export history.",
    "Business Opportunities": "Structured findings separating calculated metrics from recommended business actions.",
    "Business Questions": "Search and explore all 12 official Stage 02 business answers.",
    "Settings & Help": "Session-only workspace preferences, saved comparisons/presets, and onboarding guide.",
}


def _init_session_state(all_cities: list[str]) -> None:
    defaults: dict[str, Any] = {
        "nav_page": "Home",
        "pref_theme": "Dark",
        "pref_density": "Comfortable",
        "pref_show_optional_kpis": True,
        "pref_default_city": "All Cities",
        "pref_default_window": "Since Night Launch (2026-09-28+)",
        "saved_presets": {},
        "saved_comparisons": [],
        "saved_scenarios": [],
        "favorite_insights": [],
        "recent_sections": [],
        "recent_locations": [],
        "selected_dir_label": None,
        "export_history": [],
        "f_cities": all_cities,
        "f_date_preset": "Since Night Launch (2026-09-28+)",
        "f_months": [],
        "f_weeks": [],
        "f_dow": [],
        "f_day_type": "All",
        "f_segment": "All",
        "f_deliv_perf": "All",
        "f_exp_groups": [],
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _clear_advanced_filters() -> None:
    st.session_state.f_months = []
    st.session_state.f_weeks = []
    st.session_state.f_dow = []
    st.session_state.f_day_type = "All"
    st.session_state.f_deliv_perf = "All"
    st.session_state.f_exp_groups = []


def _reset_all_filters(all_cities: list[str]) -> None:
    pref_city = st.session_state.get("pref_default_city", "All Cities")
    st.session_state.f_cities = all_cities if pref_city == "All Cities" else [pref_city]
    st.session_state.f_date_preset = st.session_state.get("pref_default_window", "Since Night Launch (2026-09-28+)")
    st.session_state.f_segment = "All"
    _clear_advanced_filters()


def _record_export(label: str) -> None:
    ts = dt.datetime.now().strftime("%H:%M:%S")
    st.session_state.export_history.insert(0, f"{ts} — {label}")
    st.session_state.export_history = st.session_state.export_history[:10]


def _resolve_smart_search(
    query: str,
    all_cities: list[str],
    answers: pd.DataFrame,
    directory: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Deterministically map supported search queries to pages, filters, answers, or global locations."""
    q = query.strip().casefold()
    if not q:
        return {"kind": "empty"}

    matched_cities = [c for c in all_cities if c.casefold() in q]
    if "bangalore" in q or "blr" in q:
        matched_cities.append("Bengaluru")
    if "bombay" in q:
        matched_cities.append("Mumbai")
    if "gurgaon" in q:
        matched_cities.append("Gurugram")
    if "hyd" in q and "hyderabad" not in q:
        matched_cities.append("Hyderabad")
    matched_cities = list(dict.fromkeys(matched_cities))

    if len(matched_cities) >= 2 or "compare" in q:
        return {
            "kind": "navigation",
            "target_page": "City Explorer",
            "cities": matched_cities or all_cities[:2],
            "summary": f"City comparison ready for {', '.join(matched_cities or all_cities[:2])} in City Explorer.",
        }
    if any(k in q for k in ["experiment", "lift", "free delivery", "control", "week 8", "decay"]):
        return {
            "kind": "navigation",
            "target_page": "Experiments",
            "cities": matched_cities or all_cities,
            "summary": "Experiment Analysis: Free delivery achieved +14.85% aggregate lift (decayed to -0.03% in Week 8).",
        }
    if any(k in q for k in ["unit economics", "profitability", "margin", "store cost", "rider cost", "packaging"]):
        return {
            "kind": "navigation",
            "target_page": "Unit Economics" if not matched_cities else "City Explorer",
            "cities": matched_cities or all_cities,
            "summary": "Night CM is -₹21.52/order vs Day +₹97.17/order due to ₹2,300/store-night overhead.",
        }
    if matched_cities:
        return {
            "kind": "navigation",
            "target_page": "City Explorer",
            "cities": matched_cities,
            "summary": f"Showing City Explorer profile for {', '.join(matched_cities)}.",
        }

    # Check 12 business questions
    q_matches = answers.loc[
        answers.apply(lambda r: q in " ".join(r.astype(str)).casefold(), axis=1)
    ]
    if not q_matches.empty:
        top = q_matches.iloc[0]
        return {
            "kind": "question",
            "target_page": "Business Questions",
            "summary": f"Q{top['question_number']} ({top['metric_name']}): {top['final_value']}",
            "matches": q_matches[["question_number", "metric_name", "final_value", "unit"]],
        }

    if any(k in q for k in ["report", "download", "csv", "export"]):
        return {
            "kind": "navigation",
            "target_page": "Reports",
            "cities": all_cities,
            "summary": "Open Reports & Downloads to export CSV, JSON, Markdown, and charts.",
        }

    if directory is not None:
        dir_matches = filter_directory(directory, query=q)
        if not dir_matches.empty:
            top_loc = dir_matches.iloc[0]
            return {
                "kind": "directory",
                "target_page": "Global Explorer",
                "top_label": str(top_loc["display_label"]),
                "top_country": str(top_loc["country_name"]),
                "summary": f"Found {len(dir_matches):,} directory location(s) matching '{query.strip()}'. Top match: {top_loc['display_label']} ({top_loc['analytics_status']}).",
                "matches": dir_matches[["display_label", "state_province", "country_name", "population", "timezone", "analytics_status"]].head(10),
            }

    return {
        "kind": "none",
        "summary": "No direct match found. Try searching a city (Hyderabad, Bengaluru), metric (refund rate, AOV, GMV), or 'weekly experiment lift'.",
    }


def _back_to_overview_bar() -> None:
    _, col_b = st.columns([6, 1.5])
    with col_b:
        if st.button("← Back to Overview", key=f"back_{st.session_state.nav_page}", width="stretch"):
            st.session_state.nav_page = "Executive Overview"
            st.rerun()


def _render_top_navbar(all_cities: list[str], answers: pd.DataFrame, directory: pd.DataFrame | None) -> None:
    """Render the sticky horizontal top navigation bar (brand left, pages center, search/theme/settings right)."""
    current = st.session_state.nav_page
    with st.container():
        st.markdown('<div class="top-nav-anchor"></div>', unsafe_allow_html=True)
        brand_col, nav_col, util_col = st.columns([1.8, 6.8, 2.0])
        with brand_col:
            st.markdown(
                '<div class="brand-lockup">🦉 ZIPPTO <span class="brand-sub">NIGHT OWL</span></div>',
                unsafe_allow_html=True,
            )
        with nav_col:
            btn_cols = st.columns(len(TOP_NAV_ITEMS))
            for col, (page_name, icon) in zip(btn_cols, TOP_NAV_ITEMS):
                with col:
                    is_active = current == page_name
                    short_label = {
                        "Executive Overview": "Overview",
                        "City Explorer": "Cities",
                        "Night Analysis": "Night",
                        "Unit Economics": "Economics",
                        "Global Explorer": "Global",
                    }.get(page_name, page_name)
                    if st.button(
                        f"{icon} {short_label}",
                        key=f"topnav_{page_name}",
                        type="primary" if is_active else "secondary",
                        help=page_name,
                        width="stretch",
                    ):
                        st.session_state.nav_page = page_name
                        st.rerun()
        with util_col:
            u1, u2, u3 = st.columns([1.4, 0.8, 0.8])
            with u1:
                with st.popover("🔍 Search", width="stretch"):
                    gq = st.text_input("Global search", placeholder="City, metric, or lift...", key="top_global_q")
                    if gq.strip():
                        gres = _resolve_smart_search(gq, all_cities, answers, directory=directory)
                        st.caption(gres.get("summary", ""))
                        if gres["kind"] in ("navigation", "directory") and st.button("Go →", key="top_go_btn"):
                            if "cities" in gres:
                                st.session_state.f_cities = gres["cities"]
                            if "top_label" in gres:
                                st.session_state.selected_dir_label = gres["top_label"]
                            st.session_state.nav_page = gres["target_page"]
                            st.rerun()
                        elif gres["kind"] == "question" and st.button("View Q&A →", key="top_qa_btn"):
                            st.session_state.nav_page = "Business Questions"
                            st.rerun()
            with u2:
                next_theme = "Light" if st.session_state.pref_theme == "Dark" else "Dark"
                theme_icon = "☀️" if st.session_state.pref_theme == "Dark" else "🌙"
                if st.button(theme_icon, key="top_theme_toggle", help=f"Switch to {next_theme} theme", width="stretch"):
                    st.session_state.pref_theme = next_theme
                    st.rerun()
            with u3:
                if st.button("⚙️", key="top_settings_btn", type="primary" if current == "Settings & Help" else "secondary", help="Settings, Workspace & Help", width="stretch"):
                    st.session_state.nav_page = "Settings & Help"
                    st.rerun()

        # Compact responsive secondary menu for mobile / extra analytical sections
        with st.expander("☰ More Sections & Mobile Menu (Opportunities · 12 Questions · Settings)", expanded=False):
            m_cols = st.columns(4)
            extra_items = [
                ("💡 Opportunities", "Business Opportunities"),
                ("📋 12 Questions", "Business Questions"),
                ("⚙️ Settings & Help", "Settings & Help"),
                ("🏠 Home", "Home"),
            ]
            for mc, (mlabel, mtarget) in zip(m_cols, extra_items):
                with mc:
                    if st.button(mlabel, key=f"mob_{mtarget}", width="stretch"):
                        st.session_state.nav_page = mtarget
                        st.rerun()


def main() -> None:
    try:
        data = load_dashboard_data()
    except FileNotFoundError as exc:
        st.error(f"Dashboard data could not be loaded: {exc}")
        st.info("Run Stage 01 (`python -m src.clean_data`) and Stage 02 (`python -m src.analytics`) first.")
        st.stop()

    if data.get("data_mode") == "demo":
        st.warning(
            "**PUBLIC DEMO MODE** ? Interactive order-level charts, filters, "
            "operational metrics and forecasts use synthetic demonstration records. "
            "Historical business answers, unit economics and experiment reports "
            "remain aggregate results from the original project dataset. "
            "Synthetic records are not actual customer or order history. "
            "Cancellation data is unavailable in this public demo.",
        )

    delivered: pd.DataFrame = data["delivered"]
    ue_summary: pd.DataFrame = data["ue_summary"]
    ue_city: pd.DataFrame = data["ue_city"]
    exp_summary: pd.DataFrame = data["exp_summary"]
    exp_weekly: pd.DataFrame = data["exp_weekly"]
    answers: pd.DataFrame = data["answers"]
    validation: dict[str, Any] = data["validation"]

    try:
        directory: pd.DataFrame | None = load_location_directory()
    except FileNotFoundError:
        directory = None

    all_cities = sorted(delivered["city"].unique().tolist())
    all_months = sorted(delivered["order_month"].unique().tolist())
    all_weeks = sorted(delivered["order_week"].unique().tolist())
    all_exp_groups = sorted(delivered["experiment_group"].unique().tolist())
    min_date = delivered["order_date"].min()
    max_date = delivered["order_date"].max()

    _init_session_state(all_cities)
    inject_theme_css(st.session_state.pref_theme, st.session_state.pref_density)
    theme = st.session_state.pref_theme

    # Render sticky horizontal top navigation bar (primary navigation)
    _render_top_navbar(all_cities, answers, directory)

    # Sidebar: Contextual Filters Only (not primary navigation)
    with st.sidebar:
        st.markdown("#### 🔍 Contextual Filters")
        st.caption("Filters apply across analytical pages and charts.")

        selected_cities = st.multiselect(
            "City",
            options=all_cities,
            key="f_cities",
            help="Filter by canonical city (Bengaluru, Mumbai, Gurugram, Hyderabad).",
        )
        date_preset = st.radio(
            "Date Window",
            options=["Since Night Launch (2026-09-28+)", "Full 16 Weeks", "Custom"],
            key="f_date_preset",
            help="Night delivery launched on 28 Sep 2026 (Week 9).",
        )
        if date_preset == "Since Night Launch (2026-09-28+)":
            start_date, end_date = LAUNCH_DATE, max_date
        elif date_preset == "Full 16 Weeks":
            start_date, end_date = min_date, max_date
        else:
            picked = st.date_input(
                "Custom Date Range",
                value=(LAUNCH_DATE, max_date),
                min_value=min_date,
                max_value=max_date,
            )
            start_date, end_date = picked if (isinstance(picked, tuple) and len(picked) == 2) else (LAUNCH_DATE, max_date)

        segment_filter = st.radio(
            "Night vs Day",
            options=["All", "Night (00:00–04:00 IST)", "Day (04:00–24:00 IST)"],
            key="f_segment",
            help="Night = 00:00–04:00 IST; Day = all other hours.",
        )

        with st.expander("Advanced Filters", expanded=False):
            sel_months = st.multiselect("Month", options=all_months, key="f_months")
            sel_weeks = st.multiselect("ISO Week", options=all_weeks, key="f_weeks")
            sel_dow = st.multiselect("Day of Week", options=DAY_ORDER, key="f_dow")
            sel_day_type = st.radio("Weekday vs Weekend", options=["All", "Weekday", "Weekend"], key="f_day_type")
            sel_deliv_perf = st.radio("Delivery Performance", options=["All", "On-Time", "Late"], key="f_deliv_perf")
            sel_exp_groups = st.multiselect("Experiment Group", options=all_exp_groups, key="f_exp_groups")

            st.button("Clear Advanced Filters", on_click=_clear_advanced_filters, width="stretch")

        st.button("↺ Reset All Filters", on_click=_reset_all_filters, args=(all_cities,), key="btn_reset_all_filters", width="stretch")

        if st.session_state.saved_presets:
            preset_name = st.selectbox("Saved Filter Presets", options=["-- Select --"] + list(st.session_state.saved_presets.keys()))
            if preset_name != "-- Select --" and st.button("Load Preset", width="stretch"):
                for k, v in st.session_state.saved_presets[preset_name].items():
                    st.session_state[k] = v
                st.rerun()

    if not selected_cities:
        st.warning("No cities selected. Pick at least one city in the sidebar or click **Reset All Filters**.")
        st.stop()

    filtered = apply_filters(
        delivered=delivered,
        cities=selected_cities,
        start_date=start_date,
        end_date=end_date,
        months=sel_months,
        weeks=sel_weeks,
        days_of_week=sel_dow,
        day_type=sel_day_type,
        segment=segment_filter,
        delivery_perf=sel_deliv_perf,
        exp_groups=sel_exp_groups,
    )

    page = st.session_state.nav_page
    if not st.session_state.recent_sections or st.session_state.recent_sections[0] != page:
        st.session_state.recent_sections.insert(0, page)
        st.session_state.recent_sections = st.session_state.recent_sections[:5]

    night_ue = ue_summary.loc[ue_summary["segment"] == "Night"].iloc[0]
    day_ue = ue_summary.loc[ue_summary["segment"] == "Day"].iloc[0]
    exp_meta = validation["experiment_meta"]

    # Header Banner (customized headline on Home)
    hero_title = "Understand Your Night Delivery Business." if page == "Home" else page
    hero_sub = (
        "Zippto Night Owl turns 316,981 cleaned orders, city unit economics, and a 42,000-user free-delivery experiment into clear, actionable decisions."
        if page == "Home"
        else PAGE_DESCRIPTIONS[page]
    )
    st.markdown(
        f"""
        <div class="hero-banner">
            <div class="hero-badge">ZIPPTO NIGHT OWL · NIGHT DELIVERY INTELLIGENCE PLATFORM</div>
            <h1 class="hero-title">{html.escape(hero_title)}</h1>
            <p class="hero-subtitle">{html.escape(hero_sub)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Active Filter Summary Pills
    pills = [
        f"📍 {'All 4 Cities' if len(selected_cities) == len(all_cities) else ', '.join(selected_cities)}",
        f"📅 {start_date} → {end_date}",
        f"🕒 {segment_filter}",
        f"📦 {len(filtered):,} orders",
    ]
    if sel_day_type != "All":
        pills.append(f"📆 {sel_day_type}")
    if sel_deliv_perf != "All":
        pills.append(f"⏱️ {sel_deliv_perf}")
    if sel_exp_groups:
        pills.append(f"🧪 {', '.join(sel_exp_groups)}")
    st.markdown(
        '<div class="filter-bar">' + "".join(f'<span class="filter-pill">{html.escape(p)}</span>' for p in pills) + "</div>",
        unsafe_allow_html=True,
    )

    # =========================================================================
    # PAGE 1: HOME (EXECUTIVE COMMAND CENTER)
    # =========================================================================
    if page == "Home":
        cta1, cta2, cta3, _ = st.columns([1.3, 1.3, 1.3, 3.1])
        with cta1:
            if st.button("🚀 Executive Overview", type="primary", width="stretch"):
                st.session_state.nav_page = "Executive Overview"
                st.rerun()
        with cta2:
            if st.button("🏙️ City Explorer", width="stretch"):
                st.session_state.nav_page = "City Explorer"
                st.rerun()
        with cta3:
            if st.button("🌍 Global Map", width="stretch"):
                st.session_state.nav_page = "Global Explorer"
                st.rerun()

        cmd = compute_command_center_metrics(
            filtered, data["stores"], data["cost_sheet"], selected_cities, start_date, end_date
        )
        home_scorecard = compute_city_scorecard(
            filtered, data["stores"], data["cost_sheet"], selected_cities, start_date, end_date
        )
        alerts, insights = generate_command_center_alerts_and_insights(cmd, home_scorecard, exp_weekly)

        # 5 Filter-Reactive Business KPIs (varied layout: 2 primary + 3 operational)
        st.markdown("#### 📊 Live Command Center KPIs (Filter-Reactive)")
        k_top1, k_top2 = st.columns(2)
        with k_top1:
            render_kpi_card(
                "Delivered Orders & Gross GMV (Actual)",
                f"{cmd['total_orders']:,} orders · {format_inr(cmd['gross_gmv_inr'], 0)}",
                f"Net GMV (after refunds): {format_inr(cmd['net_gmv_inr'], 0)}",
                "Actual cleaned delivered orders & GMV for the active sidebar filter slice.",
                "📦",
                "Actual delivered orders and GMV (before/after linked refunds) in the selected filter window.",
                PALETTE["day"],
            )
        with k_top2:
            cm_accent = PALETTE["emerald"] if cmd["cm_total_inr"] >= 0 else PALETTE["rose"]
            render_kpi_card(
                "Contribution Margin (Allocated Estimate)",
                f"{format_inr(cmd['cm_total_inr'], 0)} ({format_inr(cmd['cm_per_order_inr'])}/order)",
                f"Includes {format_inr(cmd['allocated_night_store_cost_inr'], 0)} fixed night store overhead",
                "Net revenue minus rider, packaging (₹7), and allocated ₹2,300/store-night costs.",
                "💰",
                "Calculated using actual order net revenue & rider/packaging costs minus allocated fixed night store overhead.",
                cm_accent,
            )

        st.markdown("")
        k_sub1, k_sub2, k_sub3 = st.columns(3)
        with k_sub1:
            render_kpi_card(
                "Average Order Value (Actual)",
                format_inr(cmd["aov_inr"]),
                "Gross GMV per delivered order",
                "Reflects current city, date, and Night/Day filters.",
                "🛒",
                "Mean gross GMV per delivered order in the active filter slice.",
                PALETTE["amber"],
            )
        with k_sub2:
            render_kpi_card(
                "On-Time Delivery Rate (Actual)",
                f"{cmd['on_time_pct']:.2f}%",
                "Delivered <= promised minutes",
                "Operational SLA performance for active slice.",
                "⏱️",
                "Percentage of delivered orders arriving within promised_minutes.",
                PALETTE["emerald"],
            )
        with k_sub3:
            render_kpi_card(
                "Free-Delivery Experiment Lift (Stage 02)",
                f"+{exp_meta['pct_lift']:.2f}%",
                "Week 8 decayed to -0.03%",
                "95% CI: [+10.30%, +19.41%] across 42,000 users.",
                "🧪",
                "Official Stage 02 Welch t-test result across all 42,000 assigned users since 2026-09-28.",
                PALETTE["night"],
            )

        # Smart Analytics Search
        st.markdown("#### 🔎 Smart Analytics Search")
        sc1, sc2 = st.columns([4.5, 1.2])
        with sc1:
            smart_query = st.text_input(
                "Search cities, metrics, questions, or reports",
                placeholder='Try: "Show Hyderabad night profitability", "Compare Bengaluru and Mumbai", "What is the night refund rate?", "Show weekly experiment lift"',
                label_visibility="collapsed",
            )
        with sc2:
            run_search = st.button("Search", width="stretch")

        if smart_query.strip() or run_search:
            res = _resolve_smart_search(smart_query, all_cities, answers, directory=directory)
            if res["kind"] == "navigation":
                st.success(res["summary"])
                if st.button(f"Open {res['target_page']}", key="smart_nav_btn"):
                    st.session_state.f_cities = res["cities"]
                    st.session_state.nav_page = res["target_page"]
                    st.rerun()
            elif res["kind"] == "question":
                st.success(res["summary"])
                st.dataframe(res["matches"], width="stretch", hide_index=True)
            elif res["kind"] == "directory":
                st.info(res["summary"])
                st.dataframe(res["matches"], width="stretch", hide_index=True)
                if st.button("Explore on Interactive Global Map", key="smart_dir_btn"):
                    st.session_state.selected_dir_label = res["top_label"]
                    st.session_state.dir_country = res["top_country"]
                    st.session_state.nav_page = "Global Explorer"
                    st.rerun()
            elif res["kind"] == "none":
                st.info(res["summary"])

        # Interactive Order & Revenue Trends + Night vs Day Comparison
        trend_col, nvd_col = st.columns([1.45, 1])
        with trend_col:
            dt_df = cmd["daily_trend"]
            if dt_df.empty:
                st.info("No order trend data for the current filter selection.")
            else:
                fig_trend = go.Figure()
                fig_trend.add_trace(
                    go.Bar(
                        x=dt_df["order_date"],
                        y=dt_df["orders"],
                        name="Delivered Orders",
                        marker_color=PALETTE["day"],
                        opacity=0.72,
                        hovertemplate="%{x}<br>Orders: %{y:,}<extra></extra>",
                    )
                )
                fig_trend.add_trace(
                    go.Scatter(
                        x=dt_df["order_date"],
                        y=dt_df["gmv"],
                        name="Gross GMV (₹)",
                        yaxis="y2",
                        line=dict(color=PALETTE["night"], width=2.5),
                        hovertemplate="%{x}<br>GMV: ₹%{y:,.0f}<extra></extra>",
                    )
                )
                fig_trend.update_layout(
                    title="Daily Orders & Gross GMV Trend (Filtered)",
                    yaxis=dict(title="Orders"),
                    yaxis2=dict(title="Gross GMV (₹)", overlaying="y", side="right", showgrid=False),
                    hovermode="x unified",
                )
                st.plotly_chart(style_plotly(fig_trend, theme, height=340), width="stretch")

        with nvd_col:
            nvd_df = cmd["night_vs_day"]
            fig_nvd = px.bar(
                nvd_df,
                x="segment",
                y="cm_per_order_inr",
                color="segment",
                color_discrete_map={"Night": PALETTE["night"], "Day": PALETTE["day"]},
                text=nvd_df["cm_per_order_inr"].map(lambda v: format_inr(v)),
                title="Night vs Day CM / Order (₹)",
                labels={"segment": "Segment", "cm_per_order_inr": "CM / Order (₹)"},
            )
            fig_nvd.add_hline(y=0, line_dash="dash", line_color="#CBD5E1")
            fig_nvd.update_layout(showlegend=False)
            st.plotly_chart(style_plotly(fig_nvd, theme, height=340), width="stretch")

        # City Performance Highlights + Alerts & Rule-Based Insights
        if not home_scorecard.empty and home_scorecard["total_orders"].sum() > 0:
            st.markdown("#### 🏙️ City Performance Highlights")
            c_cols = st.columns(len(home_scorecard))
            for col, (_, crow) in zip(c_cols, home_scorecard.sort_values("night_cm_per_order_inr", ascending=False).iterrows()):
                with col:
                    render_city_destination_card(
                        city=crow["city"],
                        night_orders=int(crow["night_orders"]),
                        night_cm_order=float(crow["night_cm_per_order_inr"]),
                        aov=float(crow["aov_inr"]),
                        on_time_pct=float(crow["on_time_pct"]),
                        refund_rate_pct=float(crow["refund_rate_pct"]),
                    )

        st.markdown("")
        al_col, ins_col = st.columns(2)
        with al_col:
            st.markdown("#### 🚨 Data-Driven Business Alerts")
            if not alerts:
                st.success("No critical threshold alerts for the selected slice.")
            else:
                for al in alerts:
                    color = PALETTE["rose"] if al["severity"] == "critical" else PALETTE["amber"]
                    render_insight_card(al["title"], al["detail"], color)
        with ins_col:
            st.markdown("#### 💡 Rule-Based Business Insights")
            if not insights:
                st.info("Select both Night and Day segments to compare operational insights.")
            else:
                for ins in insights:
                    render_insight_card(ins["title"], ins["body"], PALETTE["cyan"])

        # Quick-Access Links
        st.markdown("#### 📦 Quick-Access Platform Sections")
        packages = [
            ("Executive Overview", "KPI scorecard & slice metrics.", "📊"),
            ("City Explorer", "Rank & compare Zippto cities.", "🏙️"),
            ("Night Analysis", "Night vs Day volume trends.", "🌙"),
            ("Unit Economics", "Revenue, rider & store costs.", "💰"),
            ("Experiments", "Free-delivery test & Week 8 decay.", "🧪"),
            ("Global Explorer", "34,183-city interactive world map.", "🌍"),
        ]
        p_cols = st.columns(6)
        for col, (pkg_page, pkg_desc, pkg_icon) in zip(p_cols, packages):
            with col:
                if st.button(f"{pkg_icon} {pkg_page}", key=f"pkg_{pkg_page}", width="stretch"):
                    st.session_state.nav_page = pkg_page
                    st.rerun()
                st.caption(pkg_desc)

    # =========================================================================
    # PAGE 2: EXECUTIVE OVERVIEW
    # =========================================================================
    elif page == "Executive Overview":
        launch_deliv = delivered.loc[delivered["order_date"] >= LAUNCH_DATE]
        night_ot = launch_deliv.loc[launch_deliv["is_night"], "on_time"].mean() * 100
        day_ot = launch_deliv.loc[~launch_deliv["is_night"], "on_time"].mean() * 100
        night_share = (night_ue["orders"] / (night_ue["orders"] + day_ue["orders"])) * 100

        k1, k2, k3, k4 = st.columns(4)
        with k1:
            render_kpi_card("Delivered Orders", f"{len(delivered):,}", "All 16 weeks", "Unique non-test delivered orders.", "📦", "Stage 01 cleaned delivered orders.", PALETTE["day"])
        with k2:
            render_kpi_card("Night Share", f"{night_share:.2f}%", f"{int(night_ue['orders']):,} night orders", "Share since launch (28 Sep).", "🌙", "Night = 00:00–04:00 IST.", PALETTE["night"])
        with k3:
            render_kpi_card("Night CM / Order", format_inr(night_ue["contribution_margin_per_order_inr"]), f"Day: {format_inr(day_ue['contribution_margin_per_order_inr'])}", "Unprofitable after store cost.", "📉", "Net revenue minus rider, packaging & store cost.", PALETTE["rose"])
        with k4:
            render_kpi_card("Experiment Lift", f"+{exp_meta['pct_lift']:.2f}%", "Week 8: -0.03%", "Free-delivery lift decayed.", "🧪", "42,000 assigned users since launch.", PALETTE["cyan"])

        if st.session_state.pref_show_optional_kpis:
            st.markdown("")
            o1, o2, o3, o4 = st.columns(4)
            with o1:
                render_kpi_card("Night AOV", format_inr(night_ue["gmv_inr"] / night_ue["orders"]), f"Day: {format_inr(day_ue['gmv_inr'] / day_ue['orders'])}", "Smaller night basket.", "🛒", "Average gross GMV per order.", PALETTE["amber"])
            with o2:
                render_kpi_card("Night On-Time %", f"{night_ot:.2f}%", f"Day: {day_ot:.2f}%", "Stronger night SLA.", "⏱️", "Delivered within promised_minutes.", PALETTE["emerald"])
            with o3:
                render_kpi_card("Night Repeat Rate", "85.72%", "7,687 / 8,968 users", "High customer stickiness.", "🔁", "Night customers placing >= 2 night orders.", PALETTE["night"])
            with o4:
                render_kpi_card("Night Refund Rate", "2.72%", "Day: 1.81%", "Refunded GMV / GMV.", "↩️", "Linked via parent_order_id.", PALETTE["rose"])

        st.markdown("#### Filtered Slice Summary")
        f1, f2, f3, f4 = st.columns(4)
        f1.metric("Filtered Orders", f"{len(filtered):,}")
        f2.metric("Filtered Gross GMV", format_inr(filtered["gmv"].sum(), 0))
        f3.metric("Filtered AOV", format_inr(filtered["gmv"].mean()) if len(filtered) else "₹0.00")
        f4.metric("Filtered On-Time %", f"{filtered['on_time'].mean() * 100:.2f}%" if len(filtered) else "0.00%")

    # =========================================================================
    # PAGE 3: CITY EXPLORER (DESTINATION-STYLE ZIPPTO EXPERIENCE)
    # =========================================================================
    elif page == "City Explorer":
        _back_to_overview_bar()
        scorecard = compute_city_scorecard(
            filtered, data["stores"], data["cost_sheet"], selected_cities, start_date, end_date
        )
        if scorecard.empty or scorecard["total_orders"].sum() == 0:
            st.info("No orders match the current filters. Adjust filters or click **Reset All Filters**.")
        else:
            st.markdown("#### Destination-Style City Performance Cards")
            card_cols = st.columns(len(scorecard))
            for col, (_, row) in zip(card_cols, scorecard.sort_values("night_cm_per_order_inr", ascending=False).iterrows()):
                with col:
                    render_city_destination_card(
                        city=row["city"],
                        night_orders=int(row["night_orders"]),
                        night_cm_order=float(row["night_cm_per_order_inr"]),
                        aov=float(row["aov_inr"]),
                        on_time_pct=float(row["on_time_pct"]),
                        refund_rate_pct=float(row["refund_rate_pct"]),
                    )

            st.markdown("")
            rank_metric_map = {
                "Night Orders": ("night_orders", False),
                "Net GMV (₹)": ("net_gmv_inr", False),
                "AOV (₹)": ("aov_inr", False),
                "On-Time Delivery (%)": ("on_time_pct", False),
                "Refund Rate (%)": ("refund_rate_pct", True),
                "Night CM / Order (₹)": ("night_cm_per_order_inr", False),
            }
            col_sel1, col_sel2 = st.columns(2)
            with col_sel1:
                rank_by = st.selectbox("Rank Cities By", options=list(rank_metric_map.keys()))
            with col_sel2:
                compare_cities = st.multiselect(
                    "Compare Multiple Cities (pick 2+)",
                    options=scorecard["city"].tolist(),
                    default=scorecard["city"].tolist()[: min(2, len(scorecard))],
                )
                if len(compare_cities) >= 2 and st.button("📌 Save City Comparison to Workspace"):
                    comp_label = " vs ".join(compare_cities)
                    if comp_label not in st.session_state.saved_comparisons:
                        st.session_state.saved_comparisons.append(comp_label)
                    st.success(f"Saved comparison: {comp_label} (session-only)")

            metric_col, asc = rank_metric_map[rank_by]
            ranked = scorecard.sort_values(metric_col, ascending=asc)
            fig_rank = px.bar(
                ranked,
                x="city",
                y=metric_col,
                color="city",
                color_discrete_sequence=[PALETTE["day"], PALETTE["night"], PALETTE["cyan"], PALETTE["amber"]],
                text_auto=".2f" if ("pct" in metric_col or "inr" in metric_col) else ",",
                title=f"City Ranking by {rank_by}",
                labels={"city": "City", metric_col: rank_by},
            )
            fig_rank.update_layout(showlegend=False)
            st.plotly_chart(style_plotly(fig_rank, theme, height=350), width="stretch")

            if len(compare_cities) >= 2:
                comp_df = scorecard.loc[scorecard["city"].isin(compare_cities)]
                melted = comp_df.melt(
                    id_vars=["city"],
                    value_vars=["night_aov_inr", "day_aov_inr"],
                    var_name="Segment",
                    value_name="AOV (₹)",
                )
                melted["Segment"] = melted["Segment"].map({"night_aov_inr": "Night AOV", "day_aov_inr": "Day AOV"})
                fig_cmp = px.bar(
                    melted,
                    x="city",
                    y="AOV (₹)",
                    color="Segment",
                    barmode="group",
                    color_discrete_map={"Night AOV": PALETTE["night"], "Day AOV": PALETTE["day"]},
                    title="Night vs Day AOV Across Compared Cities",
                )
                st.plotly_chart(style_plotly(fig_cmp, theme, height=330), width="stretch")

            st.markdown("#### Individual City Profile")
            focus_city = st.selectbox("Inspect City Profile", options=scorecard["city"].tolist())
            prof = scorecard.loc[scorecard["city"] == focus_city].iloc[0]
            p1, p2, p3, p4 = st.columns(4)
            p1.metric(f"{focus_city} Night Orders", f"{int(prof['night_orders']):,}", f"Share: {prof['night_share_pct']:.1f}%")
            p2.metric("Net GMV", format_inr(prof["net_gmv_inr"], 0))
            p3.metric("On-Time %", f"{prof['on_time_pct']:.2f}%", f"Night: {prof['night_on_time_pct']:.2f}%")
            p4.metric("Night CM / Order", format_inr(prof["night_cm_per_order_inr"]), f"Refund: {prof['refund_rate_pct']:.2f}%")

            st.download_button(
                "⬇️ Download City Scorecard Report (CSV)",
                data=scorecard.to_csv(index=False).encode("utf-8"),
                file_name="zippto_city_scorecard.csv",
                mime="text/csv",
                on_click=_record_export,
                args=("zippto_city_scorecard.csv",),
            )

            with st.expander("Location Data Integrity & Full Scorecard Table"):
                st.caption("Zippto operational analytics cover Bengaluru, Mumbai, Hyderabad, and Gurugram only.")
                st.dataframe(scorecard, width="stretch", hide_index=True)

    # =========================================================================
    # PAGE 4: GLOBAL EXPLORER (INTERACTIVE WORLDWIDE GEONAMES MAP)
    # =========================================================================
    elif page == "Global Explorer":
        _back_to_overview_bar()
        st.markdown("### 🌍 Global Location Directory (Offline GeoNames · 244 Countries & All 36 Indian States/UTs)")
        if directory is None:
            st.warning("Offline location directory not found. Run `python -m src.refresh_location_directory` to build it.")
        else:
            st.caption(
                "**Coverage rule:** Only **Bengaluru, Mumbai, Hyderabad, and Gurugram** have *Zippto Analytics Available*. "
                "All other cities are marked *Location Directory Only* and never display fabricated Zippto order or revenue metrics."
            )
            pop_labels = get_popular_labels(directory)
            qc1, qc2 = st.columns([1.4, 1.4])
            with qc1:
                picked_popular = st.selectbox("Popular Locations", options=["-- Choose Popular City --"] + pop_labels)
            with qc2:
                recent_opts = st.session_state.recent_locations
                picked_recent = st.selectbox(
                    "Recently Searched Locations",
                    options=["-- None Yet --"] if not recent_opts else ["-- Choose Recent --"] + recent_opts,
                )

            c_cont, c_ctry, c_state, c_search = st.columns([1, 1.2, 1.2, 1.6])
            with c_cont:
                continents = ["All"] + sorted(directory["continent"].dropna().unique().tolist())
                sel_cont = st.selectbox("Continent", options=continents, key="dir_continent")
            df_c = directory if sel_cont == "All" else directory.loc[directory["continent"] == sel_cont]
            with c_ctry:
                countries = ["All"] + sorted(df_c["country_name"].dropna().unique().tolist())
                default_ctry_idx = countries.index("India") if "India" in countries and sel_cont in ("All", "Asia") else 0
                sel_ctry = st.selectbox("Country", options=countries, index=default_ctry_idx, key="dir_country")
            df_s = df_c if sel_ctry == "All" else df_c.loc[df_c["country_name"] == sel_ctry]
            with c_state:
                states = ["All"] + sorted(df_s["state_province"].dropna().unique().tolist())
                sel_state = st.selectbox("State / Province", options=states, key="dir_state")
            with c_search:
                dir_query = st.text_input(
                    "City Autocomplete / Partial Search",
                    placeholder="e.g., Kochi, Thiruvananthapuram, Tokyo, London, Paris...",
                    key="dir_search",
                )

            dir_filtered = filter_directory(directory, sel_cont, sel_ctry, sel_state, dir_query)
            st.caption(f"Matching directory locations: **{len(dir_filtered):,}** (sorted by population)")

            if dir_filtered.empty:
                st.info("No directory locations match those filters. Try clearing the search box or switching Continent/Country.")
            else:
                # Pagination for large lists
                page_size = 25
                total_pages = max(1, (len(dir_filtered) + page_size - 1) // page_size)
                pg_col1, pg_col2 = st.columns([1, 3])
                with pg_col1:
                    dir_page = int(st.number_input("Directory Page", min_value=1, max_value=total_pages, value=1, step=1))
                page_df, _ = paginate_directory(dir_filtered, dir_page, page_size=page_size)
                with pg_col2:
                    st.caption(f"Showing page **{dir_page} of {total_pages}** ({len(page_df)} cities on this page)")

                # City selector with disambiguation label & map-click support
                city_options = page_df["display_label"].tolist()
                if picked_popular != "-- Choose Popular City --":
                    st.session_state.selected_dir_label = picked_popular
                elif picked_recent not in ("-- None Yet --", "-- Choose Recent --"):
                    st.session_state.selected_dir_label = picked_recent

                sel_label = st.session_state.selected_dir_label
                if sel_label and sel_label in directory["display_label"].values:
                    selected_row = directory.loc[directory["display_label"] == sel_label].iloc[0]
                else:
                    picked_label = st.selectbox("Select City for Location Profile (disambiguated)", options=city_options)
                    selected_row = page_df.loc[page_df["display_label"] == picked_label].iloc[0]
                    st.session_state.selected_dir_label = str(selected_row["display_label"])

                prof = format_location_profile(selected_row)
                if prof["display_label"] not in st.session_state.recent_locations:
                    st.session_state.recent_locations.insert(0, prof["display_label"])
                    st.session_state.recent_locations = st.session_state.recent_locations[:8]

                # Interactive World Map (capped at 250 markers for performance)
                map_df = build_map_subset(dir_filtered, selected_geoname_id=prof["geoname_id"], max_markers=250)
                map_df["marker_role"] = map_df["analytics_status"]
                map_df.loc[map_df["geoname_id"] == prof["geoname_id"], "marker_role"] = "Selected City"
                map_df["marker_size"] = map_df["marker_role"].map(
                    {"Selected City": 15, "Zippto Analytics Available": 12, "Location Directory Only": 7}
                ).fillna(7)

                fig_map = px.scatter_geo(
                    map_df,
                    lat="latitude",
                    lon="longitude",
                    hover_name="display_label",
                    hover_data={
                        "state_province": True,
                        "country_name": True,
                        "population": ":,",
                        "timezone": True,
                        "analytics_status": True,
                        "latitude": ":.4f",
                        "longitude": ":.4f",
                        "marker_size": False,
                        "marker_role": False,
                    },
                    custom_data=["display_label"],
                    color="marker_role",
                    size="marker_size",
                    size_max=15,
                    color_discrete_map={
                        "Selected City": PALETTE["cyan"],
                        "Zippto Analytics Available": PALETTE["emerald"],
                        "Location Directory Only": PALETTE["night"],
                    },
                    title=f"Interactive Global Location Map (showing {len(map_df):,} of {len(dir_filtered):,} matching cities — click a marker to inspect)",
                )
                fig_map.update_geos(
                    showcountries=True,
                    countrycolor="rgba(148,163,184,0.35)",
                    showcoastlines=True,
                    coastlinecolor="rgba(148,163,184,0.25)",
                    bgcolor="rgba(0,0,0,0)",
                    fitbounds="locations" if len(map_df) > 1 and sel_ctry != "All" else None,
                )
                map_event = st.plotly_chart(
                    style_plotly(fig_map, theme, height=430),
                    width="stretch",
                    on_select="rerun",
                    selection_mode="points",
                    key="global_map_chart",
                )
                if map_event and getattr(map_event, "selection", None) and map_event.selection.get("points"):
                    pt = map_event.selection["points"][0]
                    cd = pt.get("customdata")
                    if cd and len(cd) > 0 and cd[0] != st.session_state.selected_dir_label:
                        st.session_state.selected_dir_label = cd[0]
                        st.rerun()

                badge_color = PALETTE["emerald"] if prof["analytics_status"] == "Zippto Analytics Available" else PALETTE["slate"]
                pop_str = f"{prof['population']:,}" if prof["population"] is not None else "Not listed"
                render_insight_card(
                    f"📍 {prof['display_label']} — [{prof['analytics_status']}]",
                    f"<strong>State / Province:</strong> {html.escape(prof['state_province'])} | "
                    f"<strong>Country:</strong> {html.escape(prof['country_name'])} ({html.escape(prof['continent'])})<br>"
                    f"<strong>Coordinates:</strong> {prof['latitude']:.4f}, {prof['longitude']:.4f} | "
                    f"<strong>Population:</strong> {pop_str} | "
                    f"<strong>Time Zone:</strong> {html.escape(prof['timezone'])}<br>"
                    + (
                        "<strong>Zippto Coverage:</strong> Operational analytics available above in City Explorer."
                        if prof["analytics_status"] == "Zippto Analytics Available"
                        else "<strong>Zippto Coverage:</strong> Location Directory Only — Zippto does not operate here; no order, GMV, or profitability metrics exist."
                    ),
                    badge_color,
                )

                # Nearby-City Discovery & Country Overview
                nb_col, ctry_col = st.columns(2)
                with nb_col:
                    st.markdown("#### 🧭 Nearby-City Discovery (Haversine km)")
                    radius_km = st.slider("Search Radius (km)", min_value=50, max_value=1000, value=300, step=50)
                    nearby_df = find_nearby_cities(
                        directory, prof["latitude"], prof["longitude"], prof["geoname_id"], max_km=float(radius_km), limit=8
                    )
                    if nearby_df.empty:
                        st.info(f"No directory cities within {radius_km} km of {prof['city_name']}.")
                    else:
                        st.dataframe(
                            nearby_df[["city_name", "state_province", "country_name", "distance_km", "analytics_status"]],
                            width="stretch",
                            hide_index=True,
                        )
                        jump_city = st.selectbox("Jump to Nearby City", options=nearby_df["display_label"].tolist(), key="jump_nearby")
                        if st.button("Inspect Nearby City", key="btn_jump_nearby"):
                            st.session_state.selected_dir_label = jump_city
                            st.rerun()

                with ctry_col:
                    overview_country = sel_ctry if sel_ctry != "All" else prof["country_name"]
                    st.markdown(f"#### 🏳️ Country Overview: {overview_country}")
                    ov = get_country_overview(directory, overview_country)
                    o1, o2, o3 = st.columns(3)
                    o1.metric("Listed Cities", f"{ov['total_cities']:,}")
                    o2.metric("Admin Regions", f"{ov['admin_regions']:,}")
                    o3.metric("Zippto Analytics Cities", f"{len(ov['zippto_analytics_cities'])}")
                    st.dataframe(
                        ov["top_cities"][["city_name", "state_province", "population", "analytics_status"]],
                        width="stretch",
                        hide_index=True,
                    )

                with st.expander("View Paginated Directory Table & Attribution"):
                    st.dataframe(
                        page_df[["city_name", "state_province", "country_name", "continent", "population", "timezone", "analytics_status"]],
                        width="stretch",
                        hide_index=True,
                    )
                    st.caption("Attribution: GeoNames (https://download.geonames.org/export/dump/) under CC BY 4.0.")

    # =========================================================================
    # PAGE 5: NIGHT OPERATIONS INTELLIGENCE (STAGE 06)
    # =========================================================================
    elif page == "Night Analysis":
        _back_to_overview_bar()
        cancelled_df = load_cancelled_orders()
        ops = compute_night_operations_metrics(
            filtered_delivered=filtered,
            cancelled_df=cancelled_df,
            cities=selected_cities,
            start_date=start_date,
            end_date=end_date,
            segment=segment_filter,
        )

        if ops["total_delivered"] == 0:
            st.info("No delivered orders match the current filters. Adjust filters or click **Reset All Filters**.")
        else:
            # Top Operations KPIs
            total_canc = int(ops["refund_cancel_by_city"]["cancelled_orders"].sum()) if ops["refund_cancel_by_city"]["cancelled_orders"].notna().all() else None
            ok1, ok2, ok3, ok4 = st.columns(4)
            with ok1:
                render_kpi_card("Filtered Delivered Orders", f"{ops['total_delivered']:,}", "Active slice", "Cleaned delivered orders.", "📦", "Delivered orders matching current filters.", PALETTE["day"])
            with ok2:
                pk_all = f"{ops['peak_hour_overall']:02d}:00 IST" if ops["peak_hour_overall"] is not None else "N/A"
                pk_night = f"Night peak: {ops['peak_hour_night']:02d}:00 IST" if ops["peak_hour_night"] is not None else "No night orders in slice"
                render_kpi_card("Peak Demand Hour", pk_all, pk_night, "Highest hourly order volume.", "⏰", "Hour with maximum delivered orders in active slice.", PALETTE["night"])
            with ok3:
                ot_val = float(filtered["on_time"].mean() * 100.0)
                render_kpi_card("Overall On-Time %", f"{ot_val:.2f}%", f"Late: {100.0 - ot_val:.2f}%", "delivered_minutes <= promised.", "⏱️", "Share of delivered orders arriving within promised SLA.", PALETTE["emerald"])
            with ok4:
                canc_val = f"{total_canc:,}" if total_canc is not None else "Unavailable"
                render_kpi_card("Source Cancellations", canc_val, "Excluded from delivered KPIs", "Deduplicated non-test raw CANCELLED.", "🚫", "Valid non-test CANCELLED orders from data/raw/orders.csv.", PALETTE["rose"])

            st.markdown("")
            # 1. 24-Hour Demand Distribution & 2. Weekday x Hour Heatmap
            c_24h, c_heat = st.columns(2)
            with c_24h:
                h24 = ops["hourly_24h"]
                fig_24h = px.bar(
                    h24,
                    x="order_hour",
                    y="orders",
                    color="period",
                    color_discrete_map={"Night (00–04)": PALETTE["night"], "Day (04–24)": PALETTE["day"]},
                    hover_data={"on_time_pct": ":.2f", "avg_delivered_minutes": ":.1f", "late_orders": ":,"},
                    title="24-Hour Order Demand Distribution (IST)",
                    labels={"order_hour": "Hour of Day (IST)", "orders": "Delivered Orders", "period": "Period"},
                )
                if ops["peak_hour_overall"] is not None:
                    pk_hr = ops["peak_hour_overall"]
                    pk_ord = int(h24.loc[h24["order_hour"] == pk_hr, "orders"].iloc[0])
                    fig_24h.add_annotation(x=pk_hr, y=pk_ord, text=f"Peak: {pk_hr:02d}:00", showarrow=True, arrowhead=2)
                fig_24h.update_layout(xaxis=dict(dtick=2))
                st.plotly_chart(style_plotly(fig_24h, theme, height=370), width="stretch")

            with c_heat:
                hm_pivot = (
                    ops["heatmap"]
                    .pivot(index="day_of_week", columns="order_hour", values="orders")
                    .fillna(0)
                )
                fig_hm = px.imshow(
                    hm_pivot,
                    color_continuous_scale="Viridis",
                    aspect="auto",
                    labels=dict(x="Hour of Day (IST)", y="Day of Week", color="Orders"),
                    title="Weekday × Hour Demand Heatmap",
                )
                st.plotly_chart(style_plotly(fig_hm, theme, height=370), width="stretch")

            # 3. Night Demand by City & 4. Delivery-Time Distribution
            c_nc, c_deliv = st.columns(2)
            with c_nc:
                nch = ops["night_city_hours"]
                if nch.empty:
                    st.info("No Night (00:00–04:00 IST) orders in the current filter selection.")
                else:
                    fig_nch = px.line(
                        nch,
                        x="order_hour",
                        y="night_orders",
                        color="city",
                        markers=True,
                        hover_data={"on_time_pct": ":.2f", "avg_delivered_minutes": ":.1f"},
                        title="Night Demand Patterns by City (00:00–03:59 IST)",
                        labels={"order_hour": "Night Hour (IST)", "night_orders": "Night Orders"},
                    )
                    fig_nch.update_layout(xaxis=dict(dtick=1))
                    st.plotly_chart(style_plotly(fig_nch, theme, height=350), width="stretch")

            with c_deliv:
                deliv_sample = ops["delivery_sample"]
                fig_hist = px.histogram(
                    deliv_sample,
                    x="delivered_minutes",
                    color="segment",
                    nbins=25,
                    barmode="overlay",
                    opacity=0.7,
                    color_discrete_map={"Night": PALETTE["night"], "Day": PALETTE["day"]},
                    title="Delivery-Time Distribution (Minutes)",
                    labels={"delivered_minutes": "Delivered Minutes", "segment": "Segment"},
                )
                st.plotly_chart(style_plotly(fig_hist, theme, height=350), width="stretch")

            # 5. Late-Delivery Analysis & 6. Refund/Cancellation Patterns
            c_late, c_rc = st.columns(2)
            with c_late:
                late_df = ops["late_by_city_period"]
                fig_late = px.bar(
                    late_df,
                    x="city",
                    y="late_rate_pct",
                    color="segment",
                    barmode="group",
                    color_discrete_map={"Night": PALETTE["night"], "Day": PALETTE["day"]},
                    text=late_df["late_rate_pct"].map(lambda v: f"{v:.1f}%"),
                    title="Late-Delivery Rate (%) by City & Period",
                    labels={"city": "City", "late_rate_pct": "Late Rate (%)"},
                )
                st.plotly_chart(style_plotly(fig_late, theme, height=350), width="stretch")

            with c_rc:
                rc_df = ops["refund_cancel_by_city"]
                st.markdown("#### Refund & Cancellation Patterns by City")
                st.dataframe(
                    rc_df[["city", "delivered_orders", "refunded_orders", "refund_rate_pct", "cancelled_orders", "cancellation_rate_pct"]],
                    width="stretch",
                    hide_index=True,
                )
                st.caption("Refunds linked via `parent_order_id`; cancellations from deduplicated non-test `data/raw/orders.csv`.")

            # 7. Operational Hotspots & 8. Rule-Based Recommendations
            hs_col, rec_col = st.columns(2)
            with hs_col:
                st.markdown("#### 🔥 Operational Hotspots (Actual Data)")
                for hs in ops["hotspots"]:
                    render_insight_card(hs["title"], hs["detail"], PALETTE["rose"])
            with rec_col:
                st.markdown("#### 🛠️ Rule-Based Operational Recommendations")
                if not ops["recommendations"]:
                    st.info("No threshold-triggered recommendations for the current filter slice.")
                else:
                    for rec in ops["recommendations"]:
                        render_insight_card(rec["title"], rec["detail"], PALETTE["cyan"])

            # 9. Downloadable Filtered Operational Report
            st.download_button(
                "⬇️ Download Filtered Hourly Operations Report (CSV)",
                data=ops["hourly_24h"].to_csv(index=False).encode("utf-8"),
                file_name="zippto_night_operations_hourly.csv",
                mime="text/csv",
                on_click=_record_export,
                args=("zippto_night_operations_hourly.csv",),
            )

    # =========================================================================
    # PAGE 6: UNIT ECONOMICS & PROFITABILITY SIMULATOR (STAGE 07)
    # =========================================================================
    elif page == "Demand Forecast":
        render_demand_forecast_page(delivered)

    elif page == "Unit Economics":
        _back_to_overview_bar()
        ue_tab_hist, ue_tab_sim = st.tabs(
            ["📊 Historical Unit Economics (Actual Stage 02)", "🎛️ Profitability Simulator & What-If Studio (Hypothetical)"]
        )

        with ue_tab_hist:
            per_order_rows = []
            for _, row in ue_summary.loc[ue_summary["segment"].isin(["Night", "Day"])].iterrows():
                n = row["orders"]
                per_order_rows.extend(
                    [
                        {"Segment": row["segment"], "Component": "Net Revenue", "INR per Order": row["net_revenue_inr"] / n},
                        {"Segment": row["segment"], "Component": "Rider Cost", "INR per Order": -row["rider_costs_inr"] / n},
                        {"Segment": row["segment"], "Component": "Packaging Cost", "INR per Order": -row["packaging_costs_inr"] / n},
                        {"Segment": row["segment"], "Component": "Night Store Cost", "INR per Order": -row["night_store_costs_total_inr"] / n},
                        {"Segment": row["segment"], "Component": "Contribution Margin", "INR per Order": row["contribution_margin_per_order_inr"]},
                    ]
                )
            fig_ue = px.bar(
                pd.DataFrame(per_order_rows),
                x="Component",
                y="INR per Order",
                color="Segment",
                barmode="group",
                color_discrete_map={"Night": PALETTE["night"], "Day": PALETTE["day"]},
                title="Per-Order Revenue vs Cost Breakdown (₹ / Order, Actual Since Launch)",
            )
            fig_ue.add_hline(y=0, line_dash="dash", line_color="#CBD5E1")
            st.plotly_chart(style_plotly(fig_ue, theme, height=390), width="stretch")

            render_insight_card(
                "Fixed Night Store Cost Impact (Actual Stage 02)",
                "Before store overhead, night orders earn <strong>+₹48.71/order</strong>. Allocating <strong>₹2,060,800</strong> "
                "(16 night-enabled stores × 56 nights × ₹2,300) adds <strong>₹70.23/order</strong>, resulting in <strong>-₹21.52/order</strong>.",
                PALETTE["night"],
            )
            with st.expander("View Unit Economics Tables", expanded=False):
                st.dataframe(ue_summary, width="stretch", hide_index=True)
                st.dataframe(ue_city, width="stretch", hide_index=True)

        with ue_tab_sim:
            st.warning(
                "**Hypothetical Scenario Studio:** Projections below are **What-If simulations** and do not modify "
                "or replace actual Stage 02 historical results. Fixed night store overhead uses `store_cost × stores × nights` "
                "(default: `₹2,300 × 16 × 56 = ₹2,060,800`) without double-counting."
            )
            baseline_params = build_night_baseline(ue_summary, data["cost_sheet"], validation["unit_economics_reconciliation"])
            baseline_res = simulate_scenario(**baseline_params)

            ctrl_col, out_col = st.columns([1.15, 1.85])
            with ctrl_col:
                st.markdown("#### 🎛️ Scenario Inputs")
                sim_name = st.text_input("Scenario Name", value="Target Night Turnaround", key="sim_name")
                sim_aov = st.number_input("Average Order Value (₹)", min_value=100.0, max_value=2000.0, value=float(baseline_params["aov_inr"]), step=10.0)
                sim_deliv_fee = st.slider("Delivery Fee per Order (₹)", min_value=0.0, max_value=80.0, value=float(baseline_params["delivery_fee_inr"]), step=1.0)
                sim_discount = st.slider("Discount per Order (₹)", min_value=0.0, max_value=100.0, value=float(baseline_params["discount_per_order_inr"]), step=1.0)
                sim_margin = st.slider("Gross Margin (%)", min_value=10.0, max_value=45.0, value=float(baseline_params["gross_margin_pct"]), step=0.5)
                sim_rider = st.slider("Rider Cost per Order (₹)", min_value=20.0, max_value=100.0, value=float(baseline_params["rider_cost_per_order_inr"]), step=1.0)
                sim_pkg = st.slider("Packaging Cost per Order (₹)", min_value=0.0, max_value=30.0, value=float(baseline_params["packaging_cost_per_order_inr"]), step=0.5)
                sim_store_cost = st.slider("Night Store Overhead (₹/store-night)", min_value=0.0, max_value=5000.0, value=float(baseline_params["night_store_cost_per_store_night_inr"]), step=100.0)
                sim_stores = st.slider("Night-Enabled Stores", min_value=1, max_value=28, value=int(baseline_params["night_enabled_stores"]), step=1)
                sim_orders = st.slider("Expected Night Order Volume (56 nights)", min_value=5000, max_value=100000, value=int(baseline_params["expected_orders"]), step=500)

                b_save, b_clear = st.columns(2)
                scenario_params = {
                    "scenario_name": sim_name.strip() or "Custom Scenario",
                    "aov_inr": sim_aov,
                    "delivery_fee_inr": sim_deliv_fee,
                    "discount_per_order_inr": sim_discount,
                    "rider_cost_per_order_inr": sim_rider,
                    "packaging_cost_per_order_inr": sim_pkg,
                    "gross_margin_pct": sim_margin,
                    "night_store_cost_per_store_night_inr": sim_store_cost,
                    "night_enabled_stores": sim_stores,
                    "nights_count": int(baseline_params["nights_count"]),
                    "expected_orders": sim_orders,
                }
                sim_res = simulate_scenario(**scenario_params, is_actual_baseline=False)

                with b_save:
                    if st.button("💾 Save Scenario", key="btn_save_scenario", width="stretch"):
                        st.session_state.saved_scenarios.append(sim_res)
                        st.success(f"Saved '{sim_res['scenario_name']}' (session-only).")
                with b_clear:
                    if st.button("🗑️ Clear Saved", key="btn_clear_scenarios", width="stretch"):
                        st.session_state.saved_scenarios = []
                        st.rerun()

            with out_col:
                st.markdown("#### 📈 Projected Financial Outcomes (Hypothetical vs Actual Baseline)")
                sk1, sk2, sk3 = st.columns(3)
                with sk1:
                    render_kpi_card(
                        "Net Revenue / Order",
                        format_inr(sim_res["net_revenue_per_order_inr"]),
                        f"Actual Baseline: {format_inr(baseline_res['net_revenue_per_order_inr'])}",
                        f"Variable Cost: {format_inr(sim_res['variable_cost_per_order_inr'])}/order",
                        "💵",
                        "Projected net revenue per order under scenario assumptions.",
                        PALETTE["day"],
                    )
                with sk2:
                    cm_acc = PALETTE["emerald"] if (sim_res["cm_per_order_inr"] or 0) >= 0 else PALETTE["rose"]
                    render_kpi_card(
                        "Projected CM / Order",
                        format_inr(sim_res["cm_per_order_inr"] or 0.0),
                        f"Total CM: {format_inr(sim_res['total_projected_cm_inr'], 0)}",
                        f"Actual Baseline: {format_inr(baseline_res['cm_per_order_inr'] or 0.0)}/order",
                        "📊",
                        "Projected contribution margin per order after fixed store overhead.",
                        cm_acc,
                    )
                with sk3:
                    be_str = f"{sim_res['break_even_orders']:,} orders" if sim_res["break_even_orders"] is not None else "Unreachable (VM ≤ 0)"
                    imp_str = (
                        f"Need +{format_inr(sim_res['required_margin_improvement_per_order_inr'])}/order"
                        if (sim_res["required_margin_improvement_per_order_inr"] or 0) > 0
                        else "Profitable at projected volume"
                    )
                    render_kpi_card(
                        "Break-Even Volume",
                        be_str,
                        imp_str,
                        f"Fixed Overhead: {format_inr(sim_res['fixed_night_store_overhead_total_inr'], 0)}",
                        "⚖️",
                        "Orders required to cover fixed night store overhead.",
                        PALETTE["night"],
                    )

                # Charts: Waterfall + Baseline vs Scenario Comparison
                wc_col, cmp_col = st.columns(2)
                with wc_col:
                    store_per_ord = -(sim_res["fixed_night_store_overhead_total_inr"] / sim_res["expected_orders"]) if sim_res["expected_orders"] > 0 else 0.0
                    fig_wf = go.Figure(
                        go.Waterfall(
                            orientation="v",
                            measure=["relative", "relative", "relative", "relative", "total"],
                            x=["Net Revenue", "Rider Cost", "Packaging", "Store Overhead", "Projected CM"],
                            y=[
                                sim_res["net_revenue_per_order_inr"],
                                -sim_res["rider_cost_per_order_inr"],
                                -sim_res["packaging_cost_per_order_inr"],
                                store_per_ord,
                                0,
                            ],
                            text=[
                                format_inr(sim_res["net_revenue_per_order_inr"]),
                                format_inr(-sim_res["rider_cost_per_order_inr"]),
                                format_inr(-sim_res["packaging_cost_per_order_inr"]),
                                format_inr(store_per_ord),
                                format_inr(sim_res["cm_per_order_inr"] or 0.0),
                            ],
                            increasing={"marker": {"color": PALETTE["emerald"]}},
                            decreasing={"marker": {"color": PALETTE["rose"]}},
                            totals={"marker": {"color": PALETTE["night"]}},
                        )
                    )
                    fig_wf.update_layout(title="Scenario Per-Order CM Waterfall (₹)")
                    st.plotly_chart(style_plotly(fig_wf, theme, height=340), width="stretch")

                with cmp_col:
                    comp_list = [baseline_res, sim_res] + st.session_state.saved_scenarios
                    comp_df = pd.DataFrame(comp_list)
                    fig_cmp = px.bar(
                        comp_df,
                        x="scenario_name",
                        y="cm_per_order_inr",
                        color="record_type",
                        color_discrete_map={
                            "Actual Historical Result": PALETTE["slate"],
                            "Hypothetical Projection": PALETTE["night"],
                        },
                        text=comp_df["cm_per_order_inr"].map(lambda v: format_inr(v)),
                        title="Baseline vs Hypothetical Scenarios (CM / Order ₹)",
                        labels={"scenario_name": "Scenario", "cm_per_order_inr": "CM / Order (₹)", "record_type": "Type"},
                    )
                    fig_cmp.add_hline(y=0, line_dash="dash", line_color="#CBD5E1")
                    st.plotly_chart(style_plotly(fig_cmp, theme, height=340), width="stretch")

                # Break-Even Curve & Sensitivity Analysis
                be_col, sens_col = st.columns(2)
                with be_col:
                    be_df = compute_break_even_curve(scenario_params)
                    fig_be = px.line(
                        be_df,
                        x="order_volume",
                        y="projected_cm_inr",
                        markers=True,
                        title="Break-Even Curve (Total CM vs Order Volume)",
                        labels={"order_volume": "Night Orders (56 nights)", "projected_cm_inr": "Projected CM (₹)"},
                    )
                    fig_be.update_traces(line=dict(color=PALETTE["cyan"], width=3))
                    fig_be.add_hline(y=0, line_dash="dash", line_color="#CBD5E1", annotation_text="Breakeven (₹0)")
                    st.plotly_chart(style_plotly(fig_be, theme, height=330), width="stretch")

                with sens_col:
                    sens_df, sens_expl = compute_sensitivity_analysis(scenario_params)
                    fig_sens = px.bar(
                        sens_df.sort_values("cm_impact_inr"),
                        x="cm_impact_inr",
                        y="lever",
                        orientation="h",
                        color="cm_impact_inr",
                        color_continuous_scale=[PALETTE["amber"], PALETTE["emerald"]],
                        text=sens_df.sort_values("cm_impact_inr")["cm_impact_inr"].map(lambda v: f"+{format_inr(v, 0)}"),
                        title="Single-Lever Sensitivity (Total CM Impact ₹)",
                        labels={"cm_impact_inr": "Total CM Impact (₹)", "lever": "Lever"},
                    )
                    fig_sens.update_layout(coloraxis_showscale=False)
                    st.plotly_chart(style_plotly(fig_sens, theme, height=330), width="stretch")

                render_insight_card("Deterministic Sensitivity Driver", sens_expl, PALETTE["cyan"])

                st.dataframe(
                    comp_df[["scenario_name", "record_type", "expected_orders", "net_revenue_per_order_inr", "variable_cost_per_order_inr", "fixed_night_store_overhead_total_inr", "cm_per_order_inr", "total_projected_cm_inr", "break_even_orders"]],
                    width="stretch",
                    hide_index=True,
                )
                st.download_button(
                    "⬇️ Download Scenario Comparison (CSV)",
                    data=comp_df.to_csv(index=False).encode("utf-8"),
                    file_name="zippto_profitability_scenarios.csv",
                    mime="text/csv",
                    on_click=_record_export,
                    args=("zippto_profitability_scenarios.csv",),
                )

    # =========================================================================
    # PAGE 7: EXPERIMENT ANALYSIS
    # =========================================================================
    elif page == "Experiments":
        _back_to_overview_bar()
        ctrl_row = exp_summary.loc[exp_summary["experiment_group"] == "control"].iloc[0]
        treat_row = exp_summary.loc[exp_summary["experiment_group"] == "free_delivery"].iloc[0]
        e1, e2, e3, e4 = st.columns(4)
        e1.metric("Control Rate", f"{ctrl_row['night_orders_per_assigned_user']:.4f}", f"{int(ctrl_row['night_orders']):,} orders")
        e2.metric("Free Delivery Rate", f"{treat_row['night_orders_per_assigned_user']:.4f}", f"{int(treat_row['night_orders']):,} orders")
        e3.metric("Aggregate % Lift", f"+{exp_meta['pct_lift']:.2f}%", f"95% CI: [{exp_meta['ci_95_pct_lift'][0]:.2f}%, {exp_meta['ci_95_pct_lift'][1]:.2f}%]")
        e4.metric("Week 8 Lift", "-0.03%", "Down from +36.57% (Wk 1)")

        c1, c2 = st.columns(2)
        with c1:
            fig_lift = go.Figure()
            fig_lift.add_trace(
                go.Scatter(
                    x=exp_weekly["experiment_week"],
                    y=exp_weekly["pct_lift"],
                    mode="lines+markers+text",
                    text=[f"{v:+.1f}%" for v in exp_weekly["pct_lift"]],
                    textposition="top center",
                    line=dict(color=PALETTE["rose"], width=3),
                    name="Weekly % Lift",
                )
            )
            fig_lift.add_hline(y=0, line_dash="dash", line_color="#CBD5E1")
            fig_lift.update_layout(title="Weekly Lift Decay (Weeks 1–8)", xaxis_title="Week", yaxis_title="Lift (%)", xaxis=dict(dtick=1))
            st.plotly_chart(style_plotly(fig_lift, theme, height=360), width="stretch")
        with c2:
            wl = exp_weekly.melt(
                id_vars=["experiment_week"],
                value_vars=["control_rate", "free_delivery_rate"],
                var_name="Group",
                value_name="Orders / User",
            )
            wl["Group"] = wl["Group"].map({"control_rate": "Control", "free_delivery_rate": "Free Delivery"})
            fig_r = px.line(wl, x="experiment_week", y="Orders / User", color="Group", markers=True, title="Weekly Order Rate by Group")
            fig_r.update_layout(xaxis=dict(dtick=1))
            st.plotly_chart(style_plotly(fig_r, theme, height=360), width="stretch")

        render_insight_card(
            "Statistical Significance vs Business Sustainability",
            "Overall lift is statistically significant (<code>p = 1.66e-10</code>), but weekly lift decayed to "
            "<strong>-0.03% in Week 8</strong>—demonstrating novelty decay rather than durable organic growth.",
            PALETTE["cyan"],
        )

    # =========================================================================
    # PAGE 8: BUSINESS OPPORTUNITIES (CALCULATED FINDINGS VS RECOMMENDATIONS)
    # =========================================================================
    elif page == "Business Opportunities":
        _back_to_overview_bar()
        st.info("Each card separates **Calculated Findings** (from Stage 02 outputs) from **Recommended Business Actions**.")
        opportunities = [
            {
                "id": "opp_cities",
                "title": "1. Address Highest-Loss Night Cities (Hyderabad & Gurugram)",
                "finding": "Hyderabad (-₹52.14/order) and Gurugram (-₹50.65/order) account for -₹529,276.12 of the -₹631,513.43 total night loss.",
                "why": "Each city operates 4 night-enabled stores costing ₹515,200/city over 56 nights, regardless of lower night demand (5,061 and 5,239 orders).",
                "action": "Consolidate night coverage to the highest-density 2 stores per city in Hyderabad & Gurugram instead of 4.",
                "accent": PALETTE["rose"],
            },
            {
                "id": "opp_store_cost",
                "title": "2. Rebalance Fixed Night Store Overhead",
                "finding": "Night orders earn +₹48.71/order before store costs, but ₹2,060,800 in fixed store overhead (-₹70.23/order) pushes net CM to -₹21.52/order.",
                "why": "Fixed store cost is the single driver turning positive variable margin negative.",
                "action": "Test shared dark-store night hubs or shorten night operating hours to peak 00:00–02:00 IST windows.",
                "accent": PALETTE["night"],
            },
            {
                "id": "opp_aov",
                "title": "3. Close the Night vs Day AOV Gap",
                "finding": "Night AOV is ₹475.08 vs Day AOV ₹575.30 (₹100.22 smaller basket), while Night rider cost is ₹58/order vs ₹34–₹42 Day.",
                "why": "Higher fixed rider payout on smaller baskets compresses gross margin per order.",
                "action": "Introduce night minimum-order thresholds or curated late-night combos to lift night AOV toward ₹575+.",
                "accent": PALETTE["amber"],
            },
            {
                "id": "opp_exp",
                "title": "4. Replace Blanket Free Delivery with Targeted Retention",
                "finding": "Free-delivery lift decayed from +36.57% in Week 1 to -0.03% in Week 8 (aggregate +14.85%, p = 1.66e-10).",
                "why": "Waiving delivery fees sacrifices fee revenue without creating durable long-term order lift.",
                "action": "Discontinue blanket free night delivery; reserve fee waivers for high-basket orders (e.g., ≥ ₹600).",
                "accent": PALETTE["cyan"],
            },
        ]
        for opp in opportunities:
            is_fav = opp["id"] in st.session_state.favorite_insights
            render_insight_card(
                opp["title"],
                f"<strong>Calculated Finding:</strong> {opp['finding']}<br>"
                f"<strong>Why It Matters:</strong> {opp['why']}<br>"
                f"<strong>Suggested Action (Recommendation):</strong> {opp['action']}",
                opp["accent"],
            )
            btn_label = "★ Favorited" if is_fav else "☆ Save to Favorites"
            if st.button(btn_label, key=f"fav_{opp['id']}"):
                if is_fav:
                    st.session_state.favorite_insights.remove(opp["id"])
                else:
                    st.session_state.favorite_insights.append(opp["id"])
                st.rerun()

    # =========================================================================
    # PAGE 9: BUSINESS QUESTIONS
    # =========================================================================
    elif page == "Business Questions":
        _back_to_overview_bar()
        q = st.text_input("Search across the 12 business questions", placeholder="e.g., GMV, Hyderabad, refund, UTC...")
        df_q = answers[["question_number", "metric_name", "final_value", "unit", "denominator", "explanation"]].copy()
        if q.strip():
            ql = q.strip().casefold()
            df_q = df_q.loc[df_q.apply(lambda r: ql in " ".join(r.astype(str)).casefold(), axis=1)]
        st.dataframe(df_q, width="stretch", hide_index=True)

    # =========================================================================
    # PAGE 10: REPORTS & DOWNLOADS
    # =========================================================================
    elif page == "Reports":
        _back_to_overview_bar()
        st.markdown("#### Filtered Order Slice")
        st.caption(f"Current filtered slice: **{len(filtered):,}** delivered orders.")
        st.download_button(
            "⬇️ Download Filtered Orders (CSV)",
            data=filtered.to_csv(index=False).encode("utf-8"),
            file_name="zippto_filtered_orders.csv",
            mime="text/csv",
            on_click=_record_export,
            args=("zippto_filtered_orders.csv",),
        )

        st.markdown("#### Official Stage 01 & Stage 02 Report Centre")
        report_catalog = [
            ("business_answers.csv", "CSV", "All 12 Stage 02 business question answers, denominators, and explanations."),
            ("business_answers.md", "Markdown", "Formatted executive summary table of the 12 business answers."),
            ("unit_economics.csv", "CSV", "Night vs Day aggregate GMV, net revenue, rider, packaging, and store costs."),
            ("unit_economics_night_by_city.csv", "CSV", "City-level night profitability across Bengaluru, Mumbai, Gurugram, Hyderabad."),
            ("experiment_analysis.csv", "CSV", "Control vs Free Delivery rates, lift %, 95% CI, and Welch t-test p-value."),
            ("experiment_weekly.csv", "CSV", "Week 1–8 experiment stability and lift decay table."),
            ("analytics_validation.json", "JSON", "Stage 01 UTC reconciliation and Stage 02 validation metadata."),
            ("data_quality_report.json", "JSON", "Stage 01 cleaning audit counts and referential checks."),
            ("cleaning_summary.csv", "CSV", "Step-by-step row counts before and after Stage 01 cleaning."),
        ]
        cols = st.columns(3)
        for idx, (fname, ftype, fdesc) in enumerate(report_catalog):
            fpath = REPORTS_DIR / fname
            if fpath.exists():
                with cols[idx % 3]:
                    render_insight_card(f"📄 {fname} ({ftype})", fdesc, PALETTE["day"])
                    st.download_button(
                        f"Download {fname}",
                        data=fpath.read_bytes(),
                        file_name=fname,
                        key=f"dl_{fname}",
                        width="stretch",
                        on_click=_record_export,
                        args=(fname,),
                    )

        st.markdown("#### Chart Export")
        fig_exp = go.Figure(
            go.Scatter(x=exp_weekly["experiment_week"], y=exp_weekly["pct_lift"], mode="lines+markers", name="Lift %")
        )
        fig_exp.update_layout(title="Weekly Free-Delivery Lift (%)", xaxis_title="Week", yaxis_title="Lift (%)")
        style_plotly(fig_exp, theme, height=300)
        png_bytes = try_export_png(fig_exp)
        if png_bytes is not None:
            st.download_button("🖼️ Export Chart (PNG)", data=png_bytes, file_name="experiment_lift.png", mime="image/png", on_click=_record_export, args=("experiment_lift.png",))
        else:
            st.download_button(
                "🌐 Export Interactive Chart (HTML)",
                data=fig_exp.to_html(include_plotlyjs="cdn").encode("utf-8"),
                file_name="experiment_lift.html",
                mime="text/html",
                on_click=_record_export,
                args=("experiment_lift.html",),
            )

        if st.session_state.export_history:
            with st.expander("Session Export History"):
                for item in st.session_state.export_history:
                    st.write(f"- {item}")

    # =========================================================================
    # PAGE 11: SETTINGS & HELP
    # =========================================================================
    elif page == "Settings & Help":
        _back_to_overview_bar()
        st.info("Workspace preferences, saved comparisons, favorites, and export history are **session-only** and reset when your browser session ends.")

        col_s1, col_s2 = st.columns(2)
        with col_s1:
            st.markdown("#### Display Preferences")
            st.radio("Theme", options=["Dark", "Light"], key="pref_theme")
            st.radio("Display Density", options=["Comfortable", "Compact"], key="pref_density")
            st.checkbox("Show Optional KPI Cards on Overview", key="pref_show_optional_kpis")
        with col_s2:
            st.markdown("#### Default Filter Preferences")
            st.selectbox("Preferred Default City", options=["All Cities"] + all_cities, key="pref_default_city")
            st.selectbox(
                "Preferred Default Date Window",
                options=["Since Night Launch (2026-09-28+)", "Full 16 Weeks"],
                key="pref_default_window",
            )
            if st.button("Reset Preferences to Defaults", width="stretch"):
                st.session_state.pref_theme = "Dark"
                st.session_state.pref_density = "Comfortable"
                st.session_state.pref_show_optional_kpis = True
                st.session_state.pref_default_city = "All Cities"
                st.session_state.pref_default_window = "Since Night Launch (2026-09-28+)"
                st.rerun()

        st.markdown("#### User Workspace (Session-Only)")
        w1, w2, w3 = st.columns(3)
        with w1:
            st.markdown("**Recently Viewed Sections**")
            for sec in st.session_state.recent_sections:
                st.caption(f"• {sec}")
        with w2:
            st.markdown("**Saved City Comparisons**")
            if st.session_state.saved_comparisons:
                for cmp_item in st.session_state.saved_comparisons:
                    st.caption(f"• {cmp_item}")
            else:
                st.caption("None saved yet (save from City Explorer).")
        with w3:
            st.markdown("**Favorite Insights**")
            st.caption(f"{len(st.session_state.favorite_insights)} insight(s) favorited.")

        preset_input = st.text_input("Save Current Filters as Session Preset", placeholder="e.g., Hyderabad Night Only")
        if st.button("Save Preset") and preset_input.strip():
            st.session_state.saved_presets[preset_input.strip()] = {
                "f_cities": list(selected_cities),
                "f_date_preset": date_preset,
                "f_months": list(sel_months),
                "f_weeks": list(sel_weeks),
                "f_dow": list(sel_dow),
                "f_day_type": sel_day_type,
                "f_segment": segment_filter,
                "f_deliv_perf": sel_deliv_perf,
                "f_exp_groups": list(sel_exp_groups),
            }
            st.success(f"Saved preset '{preset_input.strip()}' for this session.")

        with st.expander("🎓 First-Time User Guide & Business Glossary", expanded=True):
            st.markdown(
                "**1. What Zippto Night Owl does:** Analyzes 16 weeks of cleaned quick-commerce orders to evaluate 00:00–04:00 IST Night Delivery profitability and the Free-Delivery experiment.\n\n"
                "**2. What Contribution Margin means:** `Net Revenue − Rider Cost − Packaging (₹7) − Night Store Cost (₹2,300/store-night)`. Positive means each order covers its operating costs.\n\n"
                "**3. Why Night Delivery is unprofitable (-₹21.52/order):** Fixed night store overhead (`₹70.23/order` on average) plus higher night rider payouts (`₹58/order`) exceed night net revenue.\n\n"
                "**4. How to explore cities & experiment lift:** Use **City Explorer** to compare cities side-by-side, and **Experiments** to see how `+14.85%` aggregate lift decayed to `-0.03%` by Week 8.\n\n"
                "**5. Filters & Downloads:** Use the left sidebar to slice data by city, date, or segment, and visit **Reports** to export CSVs or official Stage 02 tables."
            )


if __name__ == "__main__":
    main()
