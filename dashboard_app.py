from __future__ import annotations

import html
import re
import sqlite3
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

DB_PATH = Path("data/news.db")
SOURCE_HEALTH_PATH = Path("data/source_health.json")
SOURCES_CONFIG_PATH = Path("sources.json")
DASHBOARD_SETTINGS_PATH = Path("data/dashboard_settings.json")
DEFAULT_SETTINGS = {
    "appearance_theme": "Dark",
    "new_breaking_window_hours": 24,
}


@st.cache_data
def load_data() -> pd.DataFrame:
    if not DB_PATH.exists():
        return pd.DataFrame()
    conn = sqlite3.connect(DB_PATH)
    try:
        df = pd.read_sql_query("SELECT * FROM headlines", conn)
    finally:
        conn.close()
    if df.empty:
        return df
    df["published_at"] = pd.to_datetime(df["published_at"], utc=True, errors="coerce")
    return df.dropna(subset=["published_at"])


def _cluster_view(df: pd.DataFrame) -> pd.DataFrame:
    def first_non_empty(values: pd.Series) -> str:
        for value in values:
            text = str(value or "").strip()
            if text:
                return text
        return ""

    return (
        df.sort_values("published_at", ascending=False)
        .groupby(["cluster_id", "topic"], as_index=False)
        .agg(
            best_headline=("title", "first"),
            cluster_summary=("cluster_summary", "first"),
            cluster_score=("cluster_score", "max"),
            consecutive_days=("consecutive_days", "max"),
            active_days=("active_days", "max"),
            avg_confidence=("confidence_score", "max"),
            source_count=("source_name", "nunique"),
            countries=("source_country", lambda x: ", ".join(sorted(set(x))[:5])),
            best_link=("link", "first"),
            cluster_image_url=("image_url", first_non_empty),
            latest=("published_at", "max"),
        )
        .sort_values(["cluster_score", "source_count", "latest"], ascending=False)
    )


def _clean_cluster_summary(summary: str) -> str:
    if not isinstance(summary, str):
        return ""
    # Remove redundant lead-in like:
    # "Politics story covered by 5 sources (...)."
    return re.sub(r"^[A-Za-z]+\s+story covered by.*?\.\s*", "", summary).strip()


def _render_theme_table(df: pd.DataFrame, max_rows: int | None = None) -> None:
    view = df.copy()
    if max_rows is not None:
        view = view.head(max_rows)
    table_html = view.to_html(index=False, escape=True, classes="adaptive-table")
    st.markdown(f'<div class="adaptive-table-wrap">{table_html}</div>', unsafe_allow_html=True)


def _cluster_source_links(df: pd.DataFrame, cluster_id: str) -> list[tuple[str, str]]:
    rows = (
        df[df["cluster_id"] == cluster_id]
        .sort_values("published_at", ascending=False)
        .drop_duplicates(subset=["source_name"], keep="first")
    )
    return [(str(row["source_name"]), str(row["link"])) for _, row in rows.iterrows()]


def _cluster_source_map(df: pd.DataFrame) -> dict[str, str]:
    grouped = (
        df.groupby("cluster_id")["source_name"]
        .apply(lambda x: ", ".join(sorted(set(str(v) for v in x if str(v).strip()))))
        .to_dict()
    )
    return {str(k): str(v) for k, v in grouped.items()}


def _load_dashboard_settings() -> dict[str, int | str]:
    settings = dict(DEFAULT_SETTINGS)
    if not DASHBOARD_SETTINGS_PATH.exists():
        return settings
    try:
        raw = pd.read_json(DASHBOARD_SETTINGS_PATH, typ="series").to_dict()
    except Exception:
        return settings

    # Backward-compatible migration from older key "theme".
    appearance_theme = str(
        raw.get("appearance_theme", raw.get("theme", settings["appearance_theme"]))
    )
    if appearance_theme == "Auto":
        appearance_theme = "Dark"
    if appearance_theme in {"Light", "Dark", "Colourful"}:
        settings["appearance_theme"] = appearance_theme
    new_breaking_hours_raw = int(
        raw.get("new_breaking_window_hours", settings["new_breaking_window_hours"])
    )
    settings["new_breaking_window_hours"] = int(
        min(max(new_breaking_hours_raw, 6), 72)
    )
    return settings


def _save_dashboard_settings(settings: dict[str, int | str]) -> None:
    DASHBOARD_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    pd.Series(settings).to_json(DASHBOARD_SETTINGS_PATH, indent=2)


def _apply_theme(theme: str) -> None:
    if theme == "Light":
        app_bg = "linear-gradient(180deg, #f8fafc 0%, #eef2ff 100%)"
        ctrl_border = "#94a3b8"
        ctrl_bg = "#ffffff"
        ctrl_fg = "#0f172a"
        panel_border = "#cbd5e1"
        panel_bg = "#ffffff"
        active_tab_bg = "rgba(37, 99, 235, 0.12)"
        btn_bg = "#d1d5db"
        save_btn_bg = "#d1d5db"
        save_btn_fg = "#0f172a"
        option_hover_bg = "#d1d5db"
        option_hover_fg = "#0f172a"
        table_bg = "#ffffff"
        table_bg_alt = "#f8fafc"
        table_header_bg = "#e2e8f0"
        table_text = "#0f172a"
    elif theme == "Colourful":
        app_bg = """
            radial-gradient(1000px 500px at -8% -12%, rgba(239, 68, 68, 0.38), transparent 60%),
            radial-gradient(900px 460px at 108% -2%, rgba(245, 158, 11, 0.34), transparent 58%),
            radial-gradient(900px 460px at -8% 102%, rgba(16, 185, 129, 0.32), transparent 62%),
            radial-gradient(900px 440px at 108% 104%, rgba(59, 130, 246, 0.36), transparent 64%),
            radial-gradient(900px 380px at 52% 8%, rgba(168, 85, 247, 0.30), transparent 62%),
            linear-gradient(180deg, #fff1f2 0%, #fff7ed 24%, #ecfeff 52%, #eef2ff 100%)
        """
        ctrl_border = "#7c3aed"
        ctrl_bg = "rgba(255, 255, 255, 0.96)"
        ctrl_fg = "#111827"
        panel_border = "rgba(124, 58, 237, 0.45)"
        panel_bg = "rgba(255, 255, 255, 0.92)"
        active_tab_bg = (
            "linear-gradient(90deg, rgba(239, 68, 68, 0.18), rgba(245, 158, 11, 0.18), "
            "rgba(16, 185, 129, 0.18), rgba(59, 130, 246, 0.18), rgba(168, 85, 247, 0.18))"
        )
        btn_bg = "#d1d5db"
        save_btn_bg = "#d1d5db"
        save_btn_fg = "#111827"
        option_hover_bg = "#d1d5db"
        option_hover_fg = "#111827"
        table_bg = "rgba(255, 255, 255, 0.95)"
        table_bg_alt = "rgba(249, 250, 251, 0.95)"
        table_header_bg = "rgba(237, 233, 254, 0.95)"
        table_text = "#111827"
    else:
        app_bg = "#060b17"
        ctrl_border = "#334155"
        ctrl_bg = "#0f172a"
        ctrl_fg = "#e5e7eb"
        panel_border = "#1e293b"
        panel_bg = "#0b1220"
        active_tab_bg = "rgba(148, 163, 184, 0.20)"
        btn_bg = ctrl_bg
        save_btn_bg = "#1f2937"
        save_btn_fg = "#ffffff"
        option_hover_bg = "rgba(148, 163, 184, 0.20)"
        option_hover_fg = "#e5e7eb"
        table_bg = "#0b1220"
        table_bg_alt = "#111827"
        table_header_bg = "#1f2937"
        table_text = "#e5e7eb"

    st.markdown(
        f"""
        <style>
        :root, body, .stApp {{
            --ctrl-border: {ctrl_border};
            --ctrl-bg: {ctrl_bg};
            --ctrl-fg: {ctrl_fg};
            --panel-border: {panel_border};
            --panel-bg: {panel_bg};
            --background-color: {panel_bg};
            --secondary-background-color: {panel_bg};
            --text-color: {ctrl_fg};
            --primary-color: {ctrl_border};
            --backgroundColor: {panel_bg};
            --secondaryBackgroundColor: {panel_bg};
            --textColor: {ctrl_fg};
            --primaryColor: {ctrl_border};
            --gdg-bg-cell: {table_bg};
            --gdg-bg-cell-medium: {table_bg_alt};
            --gdg-bg-header: {table_header_bg};
            --gdg-bg-header-has-focus: {table_header_bg};
            --gdg-bg-search-result: {active_tab_bg};
            --gdg-border-color: {panel_border};
            --gdg-horizontal-border-color: {panel_border};
            --gdg-vertical-border-color: {panel_border};
            --gdg-text-dark: {table_text};
            --gdg-text-medium: {table_text};
            --gdg-accent-color: {ctrl_border};
            --gdg-accent-light: {active_tab_bg};
        }}
        .stApp {{
            background: {app_bg};
            color: {ctrl_fg};
        }}
        html, body,
        [data-testid="stAppViewContainer"],
        [data-testid="stAppViewContainer"] > .main {{
            min-height: 0 !important;
            height: auto !important;
        }}
        [data-testid="stAppViewContainer"] .main .block-container {{
            padding-bottom: 0 !important;
            margin-bottom: 0 !important;
        }}
        .stMarkdown, .stCaption, .stText, label {{
            color: {ctrl_fg} !important;
        }}
        [data-testid="stMetricLabel"] *,
        [data-testid="stMetricValue"],
        [data-testid="stMetricDelta"] * {{
            color: {ctrl_fg} !important;
            -webkit-text-fill-color: {ctrl_fg} !important;
        }}
        div[data-testid="stPopover"] > button {{
            white-space: nowrap;
            min-width: 8.5rem;
            border-radius: 10px;
            border: 1px solid {ctrl_border} !important;
            background: {btn_bg} !important;
            background-color: {btn_bg} !important;
            color: {ctrl_fg} !important;
            font-weight: 600;
        }}
        div[data-testid="stPopover"] > button[kind],
        div[data-testid="stPopover"] > button[data-testid] {{
            background: {btn_bg} !important;
            background-color: {btn_bg} !important;
            color: {ctrl_fg} !important;
            border: 1px solid {ctrl_border} !important;
        }}
        div[data-testid="stPopover"] button,
        [data-testid="stPopover"] button,
        button[aria-haspopup="dialog"] {{
            background: {btn_bg} !important;
            background-color: {btn_bg} !important;
            color: {ctrl_fg} !important;
            border: 1px solid {ctrl_border} !important;
        }}
        div[data-testid="stPopover"] > button:hover,
        div[data-testid="stPopover"] > button:focus,
        div[data-testid="stPopover"] > button:focus-visible,
        div[data-testid="stPopover"] > button:active {{
            color: {ctrl_fg} !important;
            border-color: {ctrl_border} !important;
            background: {btn_bg} !important;
            background-color: {btn_bg} !important;
        }}
        div[data-testid="stPopover"] button:hover,
        div[data-testid="stPopover"] button:focus,
        button[aria-haspopup="dialog"]:hover,
        button[aria-haspopup="dialog"]:focus {{
            color: {ctrl_fg} !important;
            border-color: {ctrl_border} !important;
            background: {btn_bg} !important;
            background-color: {btn_bg} !important;
        }}
        .stButton>button {{
            border-radius: 10px;
            border: 1px solid {ctrl_border} !important;
            background: {btn_bg} !important;
            background-color: {btn_bg} !important;
            color: {ctrl_fg} !important;
        }}
        .stForm [data-testid="stFormSubmitButton"] > button,
        .stFormSubmitButton > button,
        [data-testid="stFormSubmitButton"] > button,
        div[data-baseweb="popover"] [data-testid="stFormSubmitButton"] > button,
        div[data-baseweb="popover"] button[kind="primary"] {{
            background: {save_btn_bg} !important;
            background-color: {save_btn_bg} !important;
            color: {save_btn_fg} !important;
            -webkit-text-fill-color: {save_btn_fg} !important;
            border: 1px solid {ctrl_border} !important;
            font-weight: 600;
        }}
        .stForm [data-testid="stFormSubmitButton"] > button:hover,
        .stForm [data-testid="stFormSubmitButton"] > button:focus,
        [data-testid="stFormSubmitButton"] > button:hover,
        [data-testid="stFormSubmitButton"] > button:focus,
        div[data-baseweb="popover"] button[kind="primary"]:hover,
        div[data-baseweb="popover"] button[kind="primary"]:focus {{
            background: {save_btn_bg} !important;
            background-color: {save_btn_bg} !important;
            color: {save_btn_fg} !important;
            -webkit-text-fill-color: {save_btn_fg} !important;
            border: 1px solid {ctrl_border} !important;
        }}
        div[data-baseweb="popover"] {{
            background: {panel_bg} !important;
            color: {ctrl_fg} !important;
            border: 1px solid {panel_border} !important;
        }}
        div[data-baseweb="layer"] div[data-baseweb="popover"] {{
            background: {panel_bg} !important;
            color: {ctrl_fg} !important;
            border: 1px solid {panel_border} !important;
        }}
        div[data-baseweb="popover"] > div {{
            background: {panel_bg} !important;
            color: {ctrl_fg} !important;
        }}
        div[data-baseweb="popover"] * {{
            color: {ctrl_fg} !important;
        }}
        div[data-baseweb="popover"] [data-testid="stForm"] {{
            background: transparent !important;
            border: 1px solid {panel_border} !important;
            border-radius: 10px !important;
            padding: 0.5rem !important;
        }}
        div[data-baseweb="select"] > div,
        div[data-baseweb="input"] > div {{
            border: 1px solid {ctrl_border} !important;
            background: {ctrl_bg} !important;
            color: {ctrl_fg} !important;
            border-radius: 10px !important;
        }}
        div[data-baseweb="select"] span,
        div[data-baseweb="select"] input,
        div[data-baseweb="input"] input {{
            color: {ctrl_fg} !important;
            -webkit-text-fill-color: {ctrl_fg} !important;
        }}
        div[data-baseweb="select"] svg {{
            color: {ctrl_fg} !important;
            opacity: 1 !important;
        }}
        div[data-baseweb="menu"],
        ul[role="listbox"],
        div[role="listbox"] {{
            background: {panel_bg} !important;
            border: 1px solid {panel_border} !important;
            color: {ctrl_fg} !important;
        }}
        div[data-baseweb="layer"] ul[role="listbox"],
        div[data-baseweb="layer"] div[role="listbox"],
        div[data-baseweb="layer"] div[data-baseweb="menu"] {{
            background: {panel_bg} !important;
            border: 1px solid {panel_border} !important;
            color: {ctrl_fg} !important;
        }}
        li[role="option"],
        div[role="option"] {{
            color: {ctrl_fg} !important;
            background: {panel_bg} !important;
        }}
        li[role="option"]:hover,
        div[role="option"]:hover,
        li[role="option"][data-highlighted="true"],
        div[role="option"][data-highlighted="true"],
        li[role="option"][aria-selected="true"],
        div[role="option"][aria-selected="true"] {{
            color: {option_hover_fg} !important;
            background: {option_hover_bg} !important;
        }}
        li[role="option"]:hover *,
        div[role="option"]:hover *,
        li[role="option"][data-highlighted="true"] *,
        div[role="option"][data-highlighted="true"] *,
        li[role="option"][aria-selected="true"] *,
        div[role="option"][aria-selected="true"] * {{
            color: {option_hover_fg} !important;
            -webkit-text-fill-color: {option_hover_fg} !important;
        }}
        .stSlider [data-baseweb="slider"] {{
            padding-top: 6px;
            padding-bottom: 2px;
        }}
        .stTabs [data-baseweb="tab-list"] {{
            border: 1px solid {panel_border};
            border-radius: 10px;
            padding: 4px;
            background: {panel_bg};
        }}
        .stTabs [data-baseweb="tab"] {{
            color: {ctrl_fg} !important;
            opacity: 0.88;
        }}
        .stTabs [data-baseweb="tab"]:hover {{
            color: {ctrl_fg} !important;
            opacity: 1;
        }}
        .stTabs [aria-selected="true"] {{
            background: {active_tab_bg} !important;
            color: {ctrl_fg} !important;
            opacity: 1 !important;
            font-weight: 600;
        }}
        [data-testid="stDataFrame"], [data-testid="stMarkdownContainer"] {{
            border-radius: 10px;
        }}
        [data-testid="stDataFrame"] {{
            border: 1px solid {panel_border} !important;
            border-radius: 10px !important;
            --gdg-bg-cell: {table_bg};
            --gdg-bg-cell-medium: {table_bg_alt};
            --gdg-bg-header: {table_header_bg};
            --gdg-bg-header-has-focus: {table_header_bg};
            --gdg-bg-search-result: {active_tab_bg};
            --gdg-border-color: {panel_border};
            --gdg-horizontal-border-color: {panel_border};
            --gdg-vertical-border-color: {panel_border};
            --gdg-text-dark: {table_text};
            --gdg-text-medium: {table_text};
            --gdg-header-font-style: 600 13px;
            --gdg-accent-color: {ctrl_border};
            --gdg-accent-light: {active_tab_bg};
        }}
        [data-testid="stDataFrame"] *,
        [data-testid="stDataFrameGlideDataEditor"],
        [data-testid="stDataFrameGlideDataEditor"] * {{
            --gdg-bg-cell: {table_bg};
            --gdg-bg-cell-medium: {table_bg_alt};
            --gdg-bg-header: {table_header_bg};
            --gdg-bg-header-has-focus: {table_header_bg};
            --gdg-bg-search-result: {active_tab_bg};
            --gdg-border-color: {panel_border};
            --gdg-horizontal-border-color: {panel_border};
            --gdg-vertical-border-color: {panel_border};
            --gdg-text-dark: {table_text};
            --gdg-text-medium: {table_text};
            --gdg-accent-color: {ctrl_border};
            --gdg-accent-light: {active_tab_bg};
        }}
        [data-testid="stDataFrame"] div[role="grid"],
        [data-testid="stDataFrame"] table {{
            background: {table_bg} !important;
            color: {table_text} !important;
        }}
        [data-testid="stDataFrame"] canvas {{
            background: {table_bg} !important;
        }}
        [data-testid="stDataFrame"] th,
        [data-testid="stDataFrame"] thead tr {{
            background: {table_header_bg} !important;
            color: {table_text} !important;
        }}
        [data-testid="stDataFrame"] td,
        [data-testid="stDataFrame"] tr {{
            color: {table_text} !important;
        }}
        .adaptive-table-wrap {{
            border: 1px solid {panel_border};
            border-radius: 10px;
            overflow: auto;
            background: {table_bg};
            max-height: 620px;
        }}
        .adaptive-table {{
            width: 100%;
            border-collapse: collapse;
            color: {table_text};
            font-size: 0.95rem;
            background: {table_bg};
        }}
        .adaptive-table thead tr {{
            background: {table_header_bg};
        }}
        .adaptive-table th, .adaptive-table td {{
            border-bottom: 1px solid {panel_border};
            text-align: left;
            padding: 0.55rem 0.7rem;
            vertical-align: top;
            color: {table_text};
        }}
        .adaptive-table tbody tr:nth-child(even) {{
            background: {table_bg_alt};
        }}
        .adaptive-table tbody tr:hover {{
            background: {active_tab_bg};
        }}
        .footer-list {{
            margin: 0;
            padding-left: 1rem;
            line-height: 1.25;
        }}
        .footer-list li {{
            margin: 0.12rem 0;
        }}
        .footer-list li:last-child {{
            margin-bottom: 0;
        }}
        [data-testid="stForm"], [data-testid="stExpander"], [data-testid="stPopover"] {{
            border-color: {panel_border} !important;
        }}
        @media (max-width: 900px) {{
            div[data-testid="stPopover"] > button {{
                min-width: 7rem;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_settings_button(settings: dict[str, int | str]) -> dict[str, int | str]:
    with st.popover("Settings", use_container_width=True):
        with st.form("dashboard_settings_form"):
            theme = st.radio(
                "Appearance theme",
                ["Light", "Dark", "Colourful"],
                index=["Light", "Dark", "Colourful"].index(str(settings["appearance_theme"])),
                horizontal=True,
            )
            new_breaking_window_hours = st.slider(
                "New & Breaking window (hours)",
                min_value=6,
                max_value=72,
                value=int(settings["new_breaking_window_hours"]),
            )
            save_clicked = st.form_submit_button("Save settings")

        if save_clicked:
            updated = {
                "appearance_theme": theme,
                "new_breaking_window_hours": int(new_breaking_window_hours),
            }
            _save_dashboard_settings(updated)
            st.rerun()
    return settings


def _render_page_header(df: pd.DataFrame, settings: dict[str, int | str]) -> dict[str, int | str]:
    latest = df["published_at"].max()
    latest_text = latest.strftime("%Y-%m-%d %H:%M UTC") if pd.notna(latest) else "n/a"
    headline_rows = len(df)
    unique_topics = df["topic"].nunique()
    topic_names = sorted(str(topic).strip() for topic in df["topic"].dropna().unique().tolist())
    topic_hover_text = html.escape(", ".join(topic_names) if topic_names else "No topics")
    unique_clusters = df["cluster_id"].nunique()
    translated_items = int((df["detected_language"] != "en").sum())

    title_col, stats_col, settings_col = st.columns([5, 4, 1], vertical_alignment="center")
    with title_col:
        st.markdown("## News Intelligence Dashboard")
    with stats_col:
        unique_topics_html = (
            f'<span title="{topic_hover_text}">'
            f"<strong>Unique Topics</strong>: {unique_topics}</span>"
        )
        st.markdown(
            f"**Headline Rows**: {headline_rows}  |  "
            f"{unique_topics_html}\n\n"
            f"**Unique Clusters**: {unique_clusters}  |  "
            f"**Translated Items**: {translated_items}",
            unsafe_allow_html=True,
        )
    with settings_col:
        settings = _render_settings_button(settings)

    st.caption(
        f"Coverage window: last 7 days | Latest item: {latest_text} | Public multi-source feed."
    )
    st.divider()
    return settings


def _source_health_metrics() -> dict[str, int]:
    configured_sources = 0
    configured_names: set[str] = set()
    reachable_today = 0
    skipped_today = 0
    removed_7d = 0

    if SOURCES_CONFIG_PATH.exists():
        try:
            configured = pd.read_json(SOURCES_CONFIG_PATH)
            configured_sources = len(configured)
            if "name" in configured.columns:
                configured_names = {
                    str(name).strip() for name in configured["name"].tolist() if str(name).strip()
                }
        except Exception:
            configured_sources = 0
            configured_names = set()

    if SOURCE_HEALTH_PATH.exists():
        try:
            health_df = pd.read_json(SOURCE_HEALTH_PATH).T
        except Exception:
            health_df = pd.DataFrame()
        if not health_df.empty:
            if configured_names:
                health_for_counts = health_df[health_df.index.astype(str).isin(configured_names)]
            else:
                health_for_counts = health_df

            today_str = pd.Timestamp.utcnow().date().isoformat()
            reachable_today = int(
                (
                    (health_for_counts.get("last_health_update_date", "") == today_str)
                    & (health_for_counts.get("last_health_outcome", "") == "success")
                    & (health_for_counts.get("active", True) == True)  # noqa: E712
                ).sum()
            )
            skipped_today = int(
                (
                    (health_for_counts.get("last_health_update_date", "") == today_str)
                    & (health_for_counts.get("last_health_outcome", "") == "failure")
                    & (health_for_counts.get("active", True) == True)  # noqa: E712
                ).sum()
            )

            if "removed_from_sources_at" in health_df.columns:
                removed_times = pd.to_datetime(
                    health_df["removed_from_sources_at"], utc=True, errors="coerce"
                )
                cutoff = pd.Timestamp.utcnow() - pd.Timedelta(days=7)
                removed_7d = int((removed_times >= cutoff).sum())

    return {
        "configured_sources": configured_sources,
        "reachable_today": reachable_today,
        "skipped_today": skipped_today,
        "removed_7d": removed_7d,
    }


def _render_footer_column(title: str, items: list[str]) -> None:
    st.markdown(f"**{title}**")
    rows = "".join(f"<li>{html.escape(item)}</li>" for item in items)
    st.markdown(f"<ul class='footer-list'>{rows}</ul>", unsafe_allow_html=True)


def _render_page_footer(df: pd.DataFrame, cluster_view: pd.DataFrame) -> None:
    st.divider()
    source_health = _source_health_metrics()

    avg_sources = float(cluster_view["source_count"].mean()) if not cluster_view.empty else 0.0
    single_pct = (
        float((cluster_view["source_count"] == 1).mean() * 100)
        if not cluster_view.empty
        else 0.0
    )
    multi_pct = (
        float((cluster_view["source_count"] > 1).mean() * 100)
        if not cluster_view.empty
        else 0.0
    )

    median_conf = float(df["confidence_score"].median()) if not df.empty else 0.0
    high_conf_pct = float((df["confidence_score"] >= 80).mean() * 100) if not df.empty else 0.0
    low_conf_pct = float((df["confidence_score"] < 50).mean() * 100) if not df.empty else 0.0

    f1, f2, f3 = st.columns(3)
    with f1:
        _render_footer_column(
            "Source Health",
            [
                f"Configured: {source_health['configured_sources']}",
                f"Reachable today: {source_health['reachable_today']}",
                f"Skipped today: {source_health['skipped_today']}",
                f"Auto-removed (7d): {source_health['removed_7d']}",
            ],
        )
    with f2:
        _render_footer_column(
            "Coverage Quality",
            [
                f"Avg sources/cluster: {avg_sources:.2f}",
                f"Single-source clusters: {single_pct:.1f}%",
                f"Multi-source clusters: {multi_pct:.1f}%",
            ],
        )
    with f3:
        _render_footer_column(
            "Confidence Overview",
            [
                f"Median confidence: {median_conf:.1f}",
                f"High confidence (>=80): {high_conf_pct:.1f}%",
                f"Low confidence (<50): {low_conf_pct:.1f}%",
            ],
        )


@st.cache_data(ttl=6 * 3600)
def _og_image_from_url(url: str) -> str:
    try:
        response = requests.get(
            url,
            timeout=6,
            headers={"User-Agent": "weekly-news-crawler-dashboard/0.1"},
        )
        response.raise_for_status()
        html = response.text
    except Exception:
        return ""

    patterns = [
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
        r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
    ]
    for pattern in patterns:
        match = re.search(pattern, html, flags=re.I)
        if match:
            return match.group(1).strip()
    return ""


def _hot_categories(cluster_view: pd.DataFrame) -> list[str]:
    if cluster_view.empty:
        return []
    ranked = (
        cluster_view.assign(
            hot_component=cluster_view["cluster_score"]
            + 3.0 * cluster_view["consecutive_days"]
            + 1.0 * cluster_view["source_count"]
        )
        .groupby("topic", as_index=False)
        .agg(
            hot_score=("hot_component", "sum"),
            top_story_score=("cluster_score", "max"),
            story_count=("cluster_id", "count"),
        )
        .sort_values(["hot_score", "top_story_score", "story_count"], ascending=False)
    )
    return ranked["topic"].tolist()


def _render_top_five_zoom(cluster_view: pd.DataFrame, df: pd.DataFrame) -> None:
    st.subheader("Top 5 By Category")
    if cluster_view.empty:
        st.info("No top headlines available.")
        return

    categories = _hot_categories(cluster_view)
    selected_category = st.selectbox(
        "Category",
        categories,
        index=0,
        key="top5_category_selector",
    )

    top = (
        cluster_view[cluster_view["topic"] == selected_category]
        .sort_values(["cluster_score", "source_count", "latest"], ascending=False)
        .head(5)
        .reset_index(drop=True)
    )

    if top.empty:
        st.caption("No items for this category.")
        return

    cols = st.columns(5)
    for idx, row in top.iterrows():
        with cols[idx], st.container(border=True):
            image_url = str(row.get("cluster_image_url", "") or "").strip()
            if not image_url:
                image_url = _og_image_from_url(str(row.get("best_link", "")))
            if image_url:
                st.image(image_url, use_container_width=True)
            st.markdown(f"**#{idx + 1} {row['best_headline']}**")
            st.caption(
                f"Category: {selected_category} | Sources: {row['source_count']} | "
                f"Score: {row['cluster_score']:.1f} | Streak: {int(row['consecutive_days'])}d"
            )
            st.write(_clean_cluster_summary(row["cluster_summary"]))
            source_links = _cluster_source_links(df, str(row["cluster_id"]))
            if source_links:
                link_text = " | ".join(f"[{name}]({url})" for name, url in source_links)
                st.markdown(f"Sources: {link_text}")


def _render_new_breaking(
    df: pd.DataFrame, cluster_view: pd.DataFrame, window_hours: int = 24
) -> None:
    st.subheader(f"New & Breaking ({window_hours}h)")
    if df.empty or cluster_view.empty:
        st.info("No data available.")
        return

    window_end = df["published_at"].max()
    if pd.isna(window_end):
        st.info("No valid timestamps available.")
        return

    recent_start = window_end - pd.Timedelta(hours=window_hours)
    prior_start = recent_start - pd.Timedelta(hours=window_hours)

    recent = df[(df["published_at"] > recent_start) & (df["published_at"] <= window_end)]
    prior = df[(df["published_at"] > prior_start) & (df["published_at"] <= recent_start)]

    recent_cluster_ids = set(recent["cluster_id"].astype(str))
    prior_cluster_ids = set(prior["cluster_id"].astype(str))
    new_cluster_ids = recent_cluster_ids - prior_cluster_ids

    st.caption(
        f"Definition: clusters with at least one headline in the latest {window_hours}h and no "
        f"headlines in the {window_hours}h window before that."
    )

    metric_col1, metric_col2, metric_col3 = st.columns(3)
    metric_col1.metric("New clusters", len(new_cluster_ids))
    recent_new_count = int(recent["cluster_id"].astype(str).isin(new_cluster_ids).sum())
    metric_col2.metric("Headlines in new clusters", recent_new_count)
    metric_col3.metric("Window end (UTC)", window_end.strftime("%Y-%m-%d %H:%M"))

    if not new_cluster_ids:
        st.info("No newly emerging clusters in the latest 24h window.")
        return

    new_clusters = (
        cluster_view[cluster_view["cluster_id"].astype(str).isin(new_cluster_ids)]
        .sort_values(["cluster_score", "source_count", "latest"], ascending=False)
        .copy()
    )
    st.markdown("**New Clusters**")
    _render_theme_table(
        new_clusters[
            [
                "best_headline",
                "topic",
                "source_count",
                "cluster_score",
                "latest",
                "countries",
                "cluster_summary",
            ]
        ],
        max_rows=100,
    )

    st.markdown("**Latest Headlines In New Clusters**")
    recent_new_rows = recent[recent["cluster_id"].astype(str).isin(new_cluster_ids)].copy()
    recent_new_rows = recent_new_rows.sort_values("published_at", ascending=False)
    _render_theme_table(
        recent_new_rows[
            [
                "published_at",
                "topic",
                "source_name",
                "source_country",
                "confidence_score",
                "title",
                "link",
            ]
        ],
        max_rows=200,
    )


def main() -> None:
    st.set_page_config(page_title="Weekly News Dashboard", layout="wide")
    settings = _load_dashboard_settings()
    _apply_theme(str(settings["appearance_theme"]))

    df = load_data()
    if df.empty:
        st.warning("No data found. Run `uv run python run_pipeline.py` first.")
        return

    settings = _render_page_header(df, settings)

    cluster_view = _cluster_view(df)
    cluster_sources = _cluster_source_map(df)
    tab_top5, tab_new_breaking, tab_clusters, tab_explorer = st.tabs(
        ["Top 5", "New & Breaking (24h)", "Top Clusters", "Explorer"]
    )

    with tab_top5:
        _render_top_five_zoom(cluster_view, df)

    with tab_new_breaking:
        _render_new_breaking(df, cluster_view, int(settings["new_breaking_window_hours"]))

    with tab_clusters:
        st.subheader("Top Story Clusters")
        cluster_search = st.text_input(
            "Search clusters",
            value="",
            placeholder="Search by headline, topic, summary, or countries...",
            key="cluster_search_bar",
        )
        clusters_view = cluster_view.copy()
        if cluster_search.strip():
            term = cluster_search.strip().lower()
            search_blob = (
                clusters_view["best_headline"].fillna("")
                + " "
                + clusters_view["topic"].fillna("")
                + " "
                + clusters_view["cluster_summary"].fillna("")
                + " "
                + clusters_view["countries"].fillna("")
            ).str.lower()
            clusters_view = clusters_view[search_blob.str.contains(term, na=False)]

        _render_theme_table(
            clusters_view[
                [
                    "best_headline",
                    "topic",
                    "source_count",
                    "cluster_score",
                    "consecutive_days",
                    "latest",
                    "cluster_summary",
                    "countries",
                ]
            ],
            max_rows=100,
        )

    with tab_explorer:
        st.subheader("Headline Explorer")
        topics = ["All"] + sorted(df["topic"].dropna().unique().tolist())
        countries = ["All"] + sorted(df["source_country"].dropna().unique().tolist())
        filter_col1, filter_col2, filter_col3 = st.columns(3)
        selected_topic = filter_col1.selectbox("Topic", topics, index=0)
        selected_country = filter_col2.selectbox("Source country", countries, index=0)
        min_conf = filter_col3.slider(
            "Minimum confidence",
            min_value=0,
            max_value=100,
            value=80,
        )

        view = df.copy()
        if selected_topic != "All":
            view = view[view["topic"] == selected_topic]
        if selected_country != "All":
            view = view[view["source_country"] == selected_country]
        view = view[view["confidence_score"] >= min_conf].sort_values(
            "published_at", ascending=False
        )

        view = view.assign(
            reporting_source=view["source_name"],
            cluster_source_count=view["corroborating_sources"],
            cluster_sources=view["cluster_id"].astype(str).map(cluster_sources).fillna(""),
            content_preview=view["content"].fillna("").str.slice(0, 220),
        )
        _render_theme_table(
            view[
                [
                    "published_at",
                    "topic",
                    "confidence_score",
                    "cluster_source_count",
                    "reporting_source",
                    "cluster_sources",
                    "source_country",
                    "detected_language",
                    "title",
                    "summary",
                    "content_preview",
                    "link",
                ]
            ],
            max_rows=300,
        )

    _render_page_footer(df, cluster_view)


if __name__ == "__main__":
    main()
