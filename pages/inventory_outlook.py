import pandas as pd
import streamlit as st

from app_data import MONEY, load, series_chart, thb

outlook_chart = load("chart_outlook")
levers = load("outlook_levers", index_col="lever")["gp_impact_thb"]
detail = load("outlook_lever_detail", index_col="lever")  # before/after workings behind each lever
scen = load("outlook_scenarios", index_col="scenario")["operating_profit_3m"]
drivers = load("outlook_drivers", index_col="driver")["thb"]
pf = load("pricing_by_sku", index_col="sku").loc["PassionFruit"]

# ---- 1. If nothing changes ----------------------------------------------------------
st.subheader("1. What happens in Sep-Nov if nothing changes?", anchor=False)
other = drivers["asis_op"] - drivers["last_year_op"] - drivers["mixed_berry_gp"] - drivers["fruit_cost_vs_last_year"]
st.markdown(
    f"**The 3 months lose {thb(-drivers['asis_op'])}, about double last year's {thb(-drivers['last_year_op'])}.** "
    "The forecast is simply last year's cups for the same month, with no growth added, because cups a day are "
    "flat year on year. Mixed Berry, which has no last year, stays at its August rate. The extra loss has two "
    "causes:\n"
    f"- **Fruit costs more:** {thb(-drivers['fruit_cost_vs_last_year'])} more than at last year's prices, mostly "
    "Passion Fruit.\n"
    f"- **Mixed Berry is new and loses money:** {thb(-drivers['mixed_berry_gp'])} over the 3 months.")
assert abs(other) < 0.1 * abs(drivers["asis_op"]), "the two causes no longer explain most of the gap"
with st.container(border=True):
    st.markdown("**Every month loses more than the same month last year**")
    st.caption("Operating profit per month (gross profit minus the kitchens' fixed overhead). 'If nothing changes' "
               "= last year's cups for the same month, at today's fruit costs.")
    series_chart(outlook_chart[["month", "Last year (actual)", "As-is"]]
                 .rename(columns={"As-is": "If nothing changes"}), "month", "bar", yname="Operating profit (฿)",
                 alt="Operating profit per month, Sep-Nov: if nothing changes, every month loses more than last year")

# ---- 2. What each change adds ---------------------------------------------------------
st.subheader("2. Plan", anchor=False)
steps = [("If nothing changes", scen["As-is"], "total"),
         (f"Raise Passion Fruit to ~฿{pf['price_to_hold_margin_%']:.0f}", levers["Reprice Passion Fruit"], "change"),
         ("Remove Mixed Berry", levers["Delist Mixed Berry"], "change"),
         ("Stop Bundle Deal & Seasonal Push", levers["Stop RC101 + RC103"], "change"),
         ("Cut waste to the best kitchen's rate", levers["Waste down to best kitchen's rate"], "change"),
         ("Plan", scen["Plan"], "total")]
assert abs(scen["As-is"] + levers.sum() - scen["Plan"]) < 1, "changes don't add up to the plan"

level, rows = 0.0, []
for name, amount, kind in steps:
    # Floating bar: an invisible base holds each change where the running total stands (as on the P&L page).
    rows.append({"step": f"{name}  {'+' if kind == 'change' else ''}{thb(amount)}",
                 "base": level if kind == "change" else 0.0,
                 "Operating profit": amount if kind == "total" else 0.0,
                 "Change": amount if kind == "change" else 0.0})
    level = amount if kind == "total" else level + amount
bridge = pd.DataFrame(rows)
with st.container(border=True):
    st.markdown(f"**From {thb(scen['As-is'])} to {thb(scen['Plan'])}: Passion Fruit's price & Mixed Berry do most "
                "of the work**")
    st.caption("Operating profit over Sep-Nov 2026. Read top to bottom: each green bar is what one change adds.")
    stack = {"stack": "bridge", "stackStrategy": "all"}
    st.echarts_chart(
        {
            "legend": {"data": ["Operating profit", "Change"]},
            "tooltip": {"trigger": "item", "valueFormatter": "฿%,d"},
            "grid": {"left": 10, "right": 20, "containLabel": True},
            "dataset": {"source": bridge},
            "yAxis": {"type": "category", "inverse": True},
            "xAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
            "series": [
                {"type": "bar", "name": "base", "encode": {"y": "step", "x": "base"}, "silent": True,
                 "itemStyle": {"color": "transparent"}, "tooltip": {"show": False}, **stack},
                {"type": "bar", "name": "Operating profit", "encode": {"y": "step", "x": "Operating profit"},
                 "itemStyle": {"color": "#DC2626"}, **stack},
                {"type": "bar", "name": "Change", "encode": {"y": "step", "x": "Change"},
                 "itemStyle": {"color": "#16A34A"}, **stack},
            ],
        },
        height=320,
        alt=f"Bridge from {thb(scen['As-is'])} if nothing changes to {thb(scen['Plan'])} with the plan: Passion "
            "Fruit's price and removing Mixed Berry add the most",
    )

with st.expander("How each number is calculated", icon=":material/calculate:"):
    d = detail
    pf_, mb_, pr_, ws_ = (d.loc[n] for n in ["Reprice Passion Fruit", "Delist Mixed Berry", "Stop RC101 + RC103",
                                             "Waste down to best kitchen's rate"])
    st.dataframe(
        pd.DataFrame([
            (steps[1][0], f"{pf_.before_qty:,.0f} cups × ฿{pf_.before_per:.2f} = {thb(pf_.before_gp)}",
             f"{pf_.after_qty:,.0f} cups × ฿{pf_.after_per:.2f} = {thb(pf_.after_gp)}", pf_.adds),
            ("Remove Mixed Berry", f"{mb_.before_qty:,.0f} cups × -฿{-mb_.before_per:.2f} = {thb(mb_.before_gp)}",
             "Not sold = ฿0", mb_.adds),
            ("Stop Bundle Deal & Seasonal Push", f"{pr_.before_qty:.0f} promo days last Sep-Nov × -฿{-pr_.before_per:,.0f} "
             f"a day = {thb(pr_.before_gp)}", "Not run = ฿0", pr_.adds),
            ("Cut waste to the best kitchen's rate", f"Waste cost {thb(-ws_.before_gp)}",
             f"Waste cost {thb(-ws_.after_gp)}", ws_.adds),
        ], columns=["Change", "Before", "After", "Adds"]),
        hide_index=True,
        column_config={"Before": st.column_config.TextColumn(width="large"),
                       "After": st.column_config.TextColumn(width="large"),
                       "Adds": st.column_config.NumberColumn(format=MONEY)},
        alt="For each change: profit before and after over Sep-Nov, and what it adds",
    )
    st.caption(f"Profit per cup = price paid - commission - fruit - packaging - labor - waste, over Sep-Nov. It "
               f"includes promo-day prices and waste, so it is lower than the full-price figures on other pages. "
               f"Passion Fruit's 'after' assumes {-pf['cups_change_at_hold_price_%']:.0f}% fewer cups, a rough guess from "
               "promo days. Removing Mixed Berry assumes none of its buyers switch to another fruit. Promo loss per "
               "day is each promo's average over the year.")

# ---- 3. Is it enough? -----------------------------------------------------------------
st.subheader("3. What would it take to be profitable?", anchor=False)
lad = scen.filter(like="close Ladprao")
gap = -lad / 3  # monthly overhead cut still needed after the merge
lad_oh = load("outlook_kitchen", index_col="kitchen").loc["BKK_Ladprao", "overhead_3m"] / 3
st.markdown(
    f"**Three steps together bring Sep-Nov to break even.** The plan alone still loses {thb(-scen['Plan'])}, about "
    f"{thb(-scen['Plan'] / 3)} a month, because the low season lost money last year too.\n"
    f"1. **The plan** (step 2): the loss falls from {thb(-scen['As-is'])} to {thb(-scen['Plan'])}.\n"
    "2. **Merge BKK Ladprao into BKK Sukhumvit:** Ladprao lost money every month, so closing it saves more "
    f"overhead ({thb(lad_oh)} a month) than the profit it brings. The loss falls to {thb(-lad.max())}-"
    f"{thb(-lad.min())}, depending on how many of its customers move to Sukhumvit.\n"
    f"3. **Cut about {thb(gap.min())}-{thb(gap.max())} a month of overhead** across the 3 remaining kitchens, for "
    "example fewer staff overnight (01:00-07:00), when kitchens sell only 4% of cups. The data has no staffing "
    "costs, so this last step can't be checked yet.")

# ---- 4. Fruit orders --------------------------------------------------------------------
st.subheader("4. Ordering Approach", anchor=False)
st.markdown(
    "**Keep making cups to order, and buy fruit once a week per kitchen & item, sized to the next 7 "
    "days' forecast plus the best kitchen's waste rate.** The forecast is the average of the last 4 same weekdays. "
    "The waste allowance covers the cups expected to be thrown away, at the lowest rate any kitchen already "
    "achieves for that item.")
