import pandas as pd
import streamlit as st

from app_data import load, month_labels, nice, series_chart, thb

monthly = load("pnl_monthly")
sku = load("pnl_sku", index_col="sku")
kitchen = load("pnl_kitchen", index_col="kitchen")
platform = load("pnl_platform", index_col="platform")
pricing = load("pricing_by_sku", index_col="sku")
promo = load("promo_overview")  # one row per promo, both platforms (same as the Promotions page)
levers = load("outlook_levers", index_col="lever")["gp_impact_thb"]
scen = load("outlook_scenarios", index_col="scenario")["operating_profit_3m"]
backtest = load("prep_backtest", index_col="rule")
waste_rate = load("waste_rate_recent", index_col="kitchen")

fy = monthly[["gross_revenue", "budget_revenue_thb", "gross_profit", "budget_gross_profit_thb",
              "operating_profit"]].sum()
mb, pf = pricing.loc["MixedBerryPremium"], pricing.loc["PassionFruit"]
lad, suk = kitchen.loc["BKK_Ladprao"], kitchen.loc["BKK_Sukhumvit"]
mb_waste = waste_rate["MixedBerryPremium"]
gb_gap = platform.loc["GB", "gp_per_cup"] - platform.loc["LM", "gp_per_cup"]
months_missed = int((monthly["gp_vs_budget"] < 0).sum())

# Demand by hour: share of all cups (avg cups per kitchen-hour, summed over weekdays)
by_hour = load("chart_heatmap").groupby("hour")["avg_cups"].sum()
busy_share = by_hour.loc[10:22].sum() / by_hour.sum()  # 10:00-22:59
quiet_share = by_hour.loc[1:6].sum() / by_hour.sum()  # 01:00-06:59
quiet_cups = load("chart_heatmap").query("1 <= hour <= 6").groupby("hour")["avg_cups"].mean()
# shortcut: assumes overnight cups earn the year's average GP per cup; compute per hour from orders if this drives a decision
night_gp_per_kitchen_night = quiet_share * fy.gross_profit / len(kitchen) / 365

# Portfolio: the three cheaper items vs the rest
core = sku.loc[["Watermelon", "Pineapple", "Guava"]]
core_gp_share = core["gross_profit"].sum() / sku["gross_profit"].sum()

# Mixed Berry demand: launch month vs latest month, against the rest of the menu over the same months
cups = load("chart_monthly_sku", index_col="month")
mb_cups = cups["MixedBerryPremium"].dropna()
mb_drop = mb_cups.iloc[-1] / mb_cups.iloc[0] - 1
rest = cups.drop(columns="MixedBerryPremium").sum(axis=1)
rest_drop = rest[mb_cups.index[-1]] / rest[mb_cups.index[0]] - 1

# Budget miss split: fewer sales at the budget's margin vs thinner margin on actual sales
budget_margin = fy.budget_gross_profit_thb / fy.budget_revenue_thb
margin_effect = fy.gross_revenue * (fy.gross_profit / fy.gross_revenue - budget_margin)
volume_effect = (fy.gross_revenue - fy.budget_revenue_thb) * budget_margin

# Promotions: volume bought vs margin given away
seasonal = promo.set_index("promo").loc["RC103", "uplift_%"]
margin_lost = 1 - promo["promo_margin_per_cup"] / promo["base_margin_per_cup"]

# One small chart per insight (the brief asks for insights supported by charts)
charts = [
    (pd.DataFrame({"hour": by_hour.index.astype(str), "Share of cups": by_hour.values / by_hour.sum() * 100}),
     "hour", "bar", "%.1f%%", "% of the day's cups",
     "Share of cups by hour of day: low from 01:00 to 07:00, high from 10:00 to 23:00"),
    (sku["gross_profit"].sort_values(ascending=False).rename("Gross profit").rename(index=nice)
     .rename_axis("item").reset_index(),
     "item", "bar", "compact", "Gross profit, full year (฿)",
     "Gross profit by item: Watermelon, Pineapple and Guava earn the most, Mixed Berry is below zero"),
    # Two lines of very different size, so both are shown as % of their own March (launch month) cups
    (pd.DataFrame({"month": month_labels(pd.Series(mb_cups.index)),
                   "Mixed Berry": (mb_cups / mb_cups.iloc[0] * 100).values,
                   "Rest of menu": (rest[mb_cups.index] / rest[mb_cups.index[0]] * 100).values}),
     "month", "line", "%.0f%%", "Cups sold, % of March",
     "Monthly cups as % of March (Mixed Berry's launch month): Mixed Berry falls much faster than the rest"),
    (promo[["name", "uplift_%", "breakeven_uplift_%"]]
     .rename(columns={"name": "promo", "uplift_%": "Extra cups sold", "breakeven_uplift_%": "Needed to break even"}),
     "promo", "bar", "%.0f%%", "Extra cups vs a normal day",
     "Extra cups each promo sold vs the extra cups it needed to break even: every promo falls short"),
    (kitchen["operating_profit"].sort_values().rename("Operating profit").rename(index=nice)
     .rename_axis("kitchen").reset_index(),
     "kitchen", "bar", "compact", "Operating profit, full year (฿)",
     "Operating profit by kitchen: both Bangkok kitchens lose money, both Pattaya kitchens make money"),
]

# ---- Headline numbers (chart = the card's gap, month by month) -----------------
def gap_chart(gap: pd.Series, fmt: str, alt: str) -> None:
    """Monthly bars from zero: green above, red below (status colours: above/below target)."""
    st.echarts_chart(
        {
            "grid": {"left": 0, "right": 0, "top": 4, "bottom": 0},
            "tooltip": {"trigger": "axis", "valueFormatter": fmt},
            "dataset": {"source": pd.DataFrame({"month": month_labels(monthly["month"]), "gap": gap.values})},
            "xAxis": {"type": "category", "show": False},
            "yAxis": {"type": "value", "show": False},
            "visualMap": {"show": False, "dimension": 1,
                          "pieces": [{"lt": 0, "color": "#DC2626"}, {"gte": 0, "color": "#16A34A"}]},
            "series": [{"type": "bar", "name": "vs target", "encode": {"x": "month", "y": "gap"}}],
        },
        height=70,
        alt=alt,
    )


margin_gap = (monthly["gross_profit"] / monthly["gross_revenue"] - budget_margin) * 100
for col, (label, value, delta, vs, gap, fmt, help_) in zip(st.columns(4), [
    ("Revenue, full year", thb(fy.gross_revenue), thb(fy.gross_revenue - fy.budget_revenue_thb), "vs budget",
     monthly["gross_revenue"] - monthly["budget_revenue_thb"], "฿%,d",
     "What customers paid, before platform commission. Chart: each month vs its budget."),
    ("Gross profit, full year", thb(fy.gross_profit), thb(fy.gross_profit - fy.budget_gross_profit_thb), "vs budget",
     monthly["gp_vs_budget"], "฿%,d",
     "Revenue minus commission, fruit, packaging, labor and waste. Chart: each month vs its budget."),
    ("Operating profit, full year", thb(fy.operating_profit), thb(fy.operating_profit), "vs break-even",
     monthly["operating_profit"], "฿%,d",
     "Gross profit minus each kitchen's fixed monthly overhead. Chart: each month's operating profit."),
    ("Gross margin, full year", f"{fy.gross_profit / fy.gross_revenue:.1%}",
     f"{(fy.gross_profit / fy.gross_revenue - budget_margin) * 100:+.1f}%", "vs budget", margin_gap, "%+.1f%%",
     "Gross profit as % of revenue. The change is actual margin minus budget margin "
     f"({budget_margin:.1%}). Chart: each month's margin minus the budget's."),
]):
    with col.container(border=True, height="stretch"):
        st.metric(label, value, delta, delta_description=vs, help=help_)
        gap_chart(gap, fmt, alt=f"{label}: monthly {vs}, green above and red below")

# ---- Key insights ----------------------------------------------------------------
st.subheader("Key insights", anchor=False)
insights = [
    (":material/schedule:", "Most cups sell between 10:00 and 23:00",
     f"{busy_share:.0%} of cups sell in these 13 hours, with peaks at 12:00 and 21:00-22:00. From 01:00 to 07:00, "
     f"kitchens sell only {quiet_share:.0%} of cups (about {quiet_cups.min():.1f}-{quiet_cups.max():.1f} cups per "
     "kitchen per hour), but they stay open and staffed all night."),
    (":material/nutrition:", "Cheaper fruits earn most of the profit & Passion Fruit is squeezed",
     f"Watermelon, Pineapple and Guava earn {core_gp_share:.0%} of gross profit, at "
     f"{core['gp_margin_%'].min():.0f}-{core['gp_margin_%'].max():.0f}% margin. Passion Fruit's margin is only "
     f"{sku.loc['PassionFruit', 'gp_margin_%']:.0f}%. Its fruit cost jumped from ~฿18.5 to ~฿28 a cup in June, so "
     f"each full-price cup now earns ฿{pf.margin_per_cup_recent:.1f} instead of ฿{pf.margin_per_cup:.1f}."),
    (":material/warning:", "Mixed Berry loses money & fewer people buy it each month",
     f"Its margin for the year is {sku.loc['MixedBerryPremium', 'gp_margin_%']:.1f}%. At today's fruit cost, each "
     f"full-price cup loses ฿{-mb.margin_per_cup_recent:.1f}, and for every 100 cups sold another "
     f"{mb_waste.min() * 100:.0f}-{mb_waste.max() * 100:.0f} are thrown away. Monthly cups are down {-mb_drop:.0%} "
     f"since its March launch. The rest of the menu is down only {-rest_drop:.0%} over the same months, so the "
     "season explains only part of Mixed Berry's drop."),
    (":material/local_offer:", "Promotions buy more cups, not more profit",
     f"Every promo lifts sales by {promo['uplift_%'].min():.0f}-{promo['uplift_%'].max():.0f}%. But each promo cup "
     f"gives away {margin_lost.min():.0%}-{margin_lost.max():.0%} of its profit, and the extra cups never make up "
     f"for it. Seasonal Push barely changes demand (+{seasonal:.0f}%). Together, promos cost "
     f"{thb(-promo['incremental_profit_thb'].sum())} of profit a year."),
    (":material/storefront:", "Costs, not sales, caused most of the budget miss & both Bangkok kitchens lose money",
     f"Gross profit was {thb(fy.gross_profit)} against a {thb(fy.budget_gross_profit_thb)} budget. Of the "
     f"{thb(-(margin_effect + volume_effect))} gap, {thb(-margin_effect)} came from each sale keeping less profit "
     f"(higher fruit costs & Mixed Berry), and only {thb(-volume_effect)} from selling less. After overhead, "
     f"Ladprao lost {thb(-lad.operating_profit)} and Sukhumvit lost {thb(-suk.operating_profit)}. Both Pattaya "
     "kitchens made a profit."),
]
with st.grid(2, gap="medium"):
    for (icon, title, body), (df, x, kind, fmt, yname, alt) in zip(insights, charts):
        with st.container(border=True, height="stretch"):
            st.markdown(f"**{icon} {title}**")
            st.markdown(body)
            st.caption(alt)  # the chart's title, shown so readers know what is plotted
            series_chart(df, x, kind, alt=alt, height=220, fmt=fmt, yname=yname)


# ---- Recommendations -------------------------------------------------------------
st.subheader("Recommendations", anchor=False)
lad_scen = scen.filter(like="close Ladprao")
# Passion Fruit pause rule: fruit cost at which a full-price cup earns nothing, and cups it can lose at +5%
pf_zero_fruit = pf.net_price - pf.packaging_cost_per_cup_thb - pf.labor_cost_per_cup_thb
pf_extra = pf.base_price_thb * 0.05 * (1 - pf.commission_blend)
pf_breakeven_loss = pf_extra / (pf.margin_per_cup_recent + pf_extra)
actions = pd.DataFrame([
    ("Merge BKK Ladprao into BKK Sukhumvit", "Portfolio", "Decide", lad_scen.min() - scen["Plan"],
     "Ladprao lost money every month. Closing it adds profit even if none of its customers move to Sukhumvit, "
     "and every customer who moves adds more."),
    (f"Test a 5% price rise on the 4 remaining items in one kitchen for 4 weeks, then move Passion Fruit toward "
     f"~฿{pf['price_to_hold_margin_%']:.0f}", "Pricing", "Test first", levers.get("Reprice Passion Fruit"),
     f"Roll out if cups fall less than the break-even (~11% for Watermelon, Pineapple & Guava, "
     f"~{pf_breakeven_loss:.0%} for Passion Fruit). Pause Passion Fruit if its fruit cost passes "
     f"~฿{pf_zero_fruit:.0f} a cup or its cups fall more than ~{pf_breakeven_loss:.0%}, and bring it back when "
     "fruit costs return to normal."),
    ("Delist Mixed Berry", "Portfolio", "Do now", levers.get("Delist Mixed Berry"),
     f"It loses money at full price and its sales are down {-mb_drop:.0%} since launch. "
     "Any buyers who switch to another fruit add more profit."),
    ("Stop Bundle Deal & Seasonal Push. Keep Double Day only while new customers come back", "Promotions", "Do now",
     levers.get("Stop RC101 + RC103"),
     f"Double Day pays for itself only if each extra promo cup leads to "
     f"~{promo.set_index('promo').loc['RC102', 'repeat_cups_to_payback']:.1f} full-price cups later."),
    ("Buy fruit once a week: next week's expected cups plus a small extra for waste", "Inventory", "Do now",
     levers.get("Waste down to best kitchen's rate"),
     "Expected cups = the average of the last 4 same weekdays. The extra is set at the lowest waste rate any "
     "kitchen already achieves for that item. Cups are still made only when an order comes in. Making them in "
     f"advance would have cost {thb(backtest['cost_thb'].iloc[0] - backtest.loc['actual (today)', 'cost_thb'])} "
     "more in Jun-Aug, because unsold cups get thrown away."),
    ("Cut overnight staff (01:00-07:00)", "Operations", "Test first", None,
     f"Overnight brings only {quiet_share:.0%} of cups, about ฿{night_gp_per_kitchen_night:,.0f} profit per kitchen "
     "per night. The data has no staff costs, so check delivery-time targets first."),
    ("Nudge customers from LINE MAN (30% commission) to Grab (24%)", "Channel", "Ongoing", None,
     f"Each cup moved earns ฿{gb_gap:.1f} more profit. Not included in the outlook."),
    ("Set next year's budget by season: same yearly target, split by each month's share of sales", "Planning",
     "Next year", None,
     f"{months_missed} of 12 months 'missed' the flat budget only because demand is seasonal."),
], columns=["action", "area", "when", "impact", "note"]).sort_values("impact", ascending=False, na_position="last")
COLORS = {"Pricing": "violet", "Portfolio": "blue", "Promotions": "blue", "Inventory": "green",
          "Operations": "gray", "Channel": "orange", "Planning": "yellow"}
with st.grid(3, gap="medium"):
    for r in actions.itertuples():
        with st.container(border=True, height="stretch"):
            st.badge(r.area, color=COLORS[r.area])
            st.markdown(f"**{r.action}**")
            st.caption(r.note)
