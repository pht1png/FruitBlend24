import pandas as pd
import streamlit as st

from app_data import load, month_labels, nice, series_chart

heat = load("chart_heatmap").astype({"hour": str})  # strings: numbers on a category axis are positions
kitchen_hour = load("chart_kitchen_hour").astype({"hour": str})
cups = load("chart_monthly_sku")
monthly = cups.assign(month=lambda d: month_labels(d["month"]))
pricing = load("pricing_by_sku").assign(sku=lambda d: d["sku"].map(nice)).set_index("sku")

# Demand facts
by_hour = load("chart_heatmap").groupby("hour")["avg_cups"].sum()
busy, quiet = by_hour.loc[10:22].sum() / by_hour.sum(), by_hour.loc[1:6].sum() / by_hour.sum()
core = cups.drop(columns="MixedBerryPremium").set_index(pd.to_datetime(cups["month"])).drop(columns="month").sum(axis=1)
per_day = core / core.index.days_in_month

# Price rise maths, +5% on each item still on the menu
RISE = 0.05
rise = pricing.drop(index="Mixed Berry").copy()
rise["new_price"] = rise["base_price_thb"] * (1 + RISE)
extra = rise["base_price_thb"] * RISE * (1 - rise["commission_blend"])  # extra profit per cup kept
rise["breakeven_loss"] = extra / (rise["margin_per_cup_recent"] + extra)  # share of cups it can lose and still gain
rise["guess_loss"] = -rise["elasticity"] * RISE  # promo-based guess, see step 5
assert (rise["breakeven_loss"] > 0).all()

# ---- 1. Hours -----------------------------------------------------------------------
st.subheader("1. When do customers order?", anchor=False)
st.markdown(f"**{busy:.0%} of cups sell between 10:00 and 23:00.** Orders peak at 12:00 and 21:00-22:00, and "
            f"weekends are the busiest. From 01:00 to 07:00, kitchens sell only {quiet:.0%} of cups.")
with st.container(border=True):
    st.markdown("**Demand peaks at 12:00 and 21:00-22:00, and 01:00-07:00 is nearly empty**")
    st.caption("Average cups per kitchen, by hour and weekday. Hours with no sales count as zero, so quiet hours "
               "aren't overstated.")
    st.echarts_chart(
        {
            "tooltip": {"position": "top"},
            "dataset": {"source": heat},
            "xAxis": {"type": "category", "name": "Hour"},
            "yAxis": {"type": "category", "inverse": True},
            "visualMap": {"min": 0, "max": float(heat["avg_cups"].max()), "calculable": True,
                          "orient": "horizontal", "left": "center", "bottom": 0},
            "grid": {"bottom": 70},
            "series": [{"type": "heatmap", "encode": {"x": "hour", "y": "day_name", "value": "avg_cups"},
                        "label": {"show": True, "fontSize": 9}}],
        },
        height=380,
        alt="Demand peaks Saturday and Sunday at 21:00-22:00 and is quietest 03:00-05:00 every day",
    )

# ---- 2. Kitchens --------------------------------------------------------------------
st.subheader("2. Does it differ by kitchen?", anchor=False)
st.markdown("**Yes. Pattaya kitchens are busiest late at night, Bangkok kitchens at lunch.**")
with st.container(border=True):
    st.markdown("**Pattaya peaks at night, Bangkok at lunch**")
    st.caption("Average cups per day by hour, per kitchen.")
    series_chart(kitchen_hour, "hour", alt="Pattaya kitchens peak at 22:00, Bangkok kitchens at 12:00")

# ---- 3. Season ----------------------------------------------------------------------
st.subheader("3. How does demand move through the year?", anchor=False)
mb = cups["MixedBerryPremium"].dropna()
st.markdown(f"**Mar-May is the high season, with no growth underneath it.** The core menu sold "
            f"{per_day.iloc[-1]:,.0f} cups a day in Aug 2026, about the same as the {per_day.iloc[0]:,.0f} in "
            f"Sep 2025. Mixed Berry is down {1 - mb.iloc[-1] / mb.iloc[0]:.0%} since its launch month, much more "
            "than the season explains.")
with st.container(border=True):
    st.markdown("**Cups peak in Mar-May & Mixed Berry fades fast after launch**")
    st.caption("Monthly cups sold by item.")
    series_chart(monthly, "month", alt="Cups peak in March-May. Mixed Berry launched in March and has faded since")

# ---- 4. Do prices cover costs? ------------------------------------------------------
st.subheader("4. Does each price still cover its costs?", anchor=False)
pf, mbp = pricing.loc["Passion Fruit"], pricing.loc["Mixed Berry"]
st.markdown(f"**Four of the five do, but Passion Fruit only just. Mixed Berry doesn't.** Fruit costs rose during the year. Passion Fruit's profit per "
            f"cup fell from ฿{pf['margin_per_cup']:.1f} to ฿{pf['margin_per_cup_recent']:.1f}. Getting it back "
            f"would take a price of ~฿{pf['price_to_hold_margin_%']:.0f}, up from ฿{pf['base_price_thb']:.0f}. "
            f"Mixed Berry now loses ฿{-mbp['margin_per_cup_recent']:.1f} on every full-price cup.")
with st.container(border=True):
    st.markdown("**Passion Fruit's profit per cup halved & Mixed Berry's went below zero**")
    st.caption("Profit per full-price cup after commission and all variable costs. 'Today' = last 4 weeks of fruit "
               "cost.")
    series_chart(pricing[["margin_per_cup", "margin_per_cup_recent"]].reset_index()
                 .rename(columns={"margin_per_cup": "Year average", "margin_per_cup_recent": "Today"}),
                 "sku", "bar", fmt="฿%.1f",
                 alt="Profit per cup by item, year average vs today: Passion Fruit halved, Mixed Berry below zero")

# ---- 5. Would customers accept more? ----------------------------------------------
st.subheader("5. Would customers accept a higher price?", anchor=False)
core_be = rise.drop(index="Passion Fruit")["breakeven_loss"]
st.markdown(
    f"**Probably, but the data can't prove it.** A {RISE:.0%} rise earns more as long as it loses fewer than "
    f"~{core_be.mean():.0%} of cups on Watermelon, Pineapple and Guava, or "
    f"{rise.loc['Passion Fruit', 'breakeven_loss']:.0%} on Passion Fruit. That limit comes from profit per cup "
    "alone, with no guess about customers. The only sign of how customers react to price is promo days. They "
    f"suggest a loss of ~{rise['guess_loss'].min():.0%}-{rise['guess_loss'].max():.0%}, well inside those limits, "
    "but promo days also bring extra visibility & urgency, so treat it as a rough hint.")

with st.container(border=True):
    st.markdown(f"**A {RISE:.0%} rise can lose far more cups than promo days suggest it would, and still pay**")
    st.dataframe(
        rise[["base_price_thb", "new_price", "breakeven_loss", "guess_loss"]].reset_index(),
        hide_index=True,
        column_config={
            "sku": st.column_config.TextColumn("Item", pinned=True),
            "base_price_thb": st.column_config.NumberColumn("Price today", format="฿%.0f"),
            "new_price": st.column_config.NumberColumn(f"At +{RISE:.0%}", format="฿%.2f"),
            "breakeven_loss": st.column_config.NumberColumn(
                "Can lose up to (break-even)", format="percent",
                help="Share of cups the rise can lose and still earn as much: extra profit per cup / new profit per cup."),
            "guess_loss": st.column_config.NumberColumn(
                "Likely loss (promo-based guess)", format="percent",
                help="From discount days: cups rose about this much per 1% off. Treat as a hint, not a prediction."),
        },
        alt="For each item: today's price, the +5% price, the share of cups it can lose and still pay, and the "
            "promo-based guess of the loss",
    )

