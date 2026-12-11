"""Shared loaders and chart helper for the FruitBlend24 app (app.py + pages/).

Everything the app shows is read from data/*.csv written by 01-05, so re-running the
analysis updates the app.
"""
from pathlib import Path

import pandas as pd
import streamlit as st

DATA = Path(__file__).resolve().parent / "data"
MONEY = "฿%,d"  # column_config format for THB columns
NAMES = {"MixedBerryPremium": "Mixed Berry", "PassionFruit": "Passion Fruit"}


@st.cache_data
def load(name: str, **kw) -> pd.DataFrame:
    return pd.read_csv(DATA / f"{name}.csv", **kw)


def thb(x: float) -> str:
    """Short THB label for metrics and text: 1.23M / 405K."""
    sign, x = ("-" if x < 0 else ""), abs(x)
    return f"{sign}฿{x / 1e6:,.2f}M" if x >= 1e6 else f"{sign}฿{x / 1e3:,.0f}K"


def nice(name: str) -> str:
    """Readable SKU / kitchen names for charts and tables."""
    return NAMES.get(name, name).replace("_", " ")


def month_labels(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.strftime("%b %y")


def series_chart(df: pd.DataFrame, x: str, kind: str = "line", *, alt: str, height: int = 340,
                 fmt: str = "compact", yname: str = "") -> None:
    """One line/bar series per non-x column of a wide dataframe, drawn with st.echarts_chart; yname labels the y-axis."""
    df = df.rename(columns=nice)
    st.echarts_chart(
        {
            "legend": {"type": "scroll", "show": len(df.columns) > 2},  # one series: the title names it
            "tooltip": {"trigger": "axis", "valueFormatter": fmt},
            "dataset": {"source": df},
            "xAxis": {"type": "category"},
            "yAxis": {"type": "value", "axisLabel": {"formatter": fmt}, "name": yname,
                      "nameTextStyle": {"align": "left"}},
            "series": [{"type": kind, "name": c, "encode": {"x": x, "y": c}} for c in df.columns if c != x],
        },
        alt=alt,
        height=height,
    )


def scenario_chart(scen: pd.Series, *, alt: str) -> None:
    """Sep-Nov operating profit per scenario as sorted horizontal bars; the amount sits in each row label."""
    s = scen.sort_values()
    st.echarts_chart(
        {
            "tooltip": {"trigger": "axis", "valueFormatter": "฿%,d"},
            "grid": {"left": 10, "right": 20, "containLabel": True},
            "dataset": {"source": s.rename(lambda n: f"{n}  {thb(s[n])}").rename("THB").rename_axis("scenario")
                        .reset_index()},
            "yAxis": {"type": "category"},
            "xAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
            "series": [{"type": "bar", "name": "Operating profit", "encode": {"y": "scenario", "x": "THB"}}],
        },
        height=60 + 40 * len(s),
        alt=alt,
    )
