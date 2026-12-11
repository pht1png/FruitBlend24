import pandas as pd
import streamlit as st

from app_data import MONEY, load, month_labels, nice, series_chart, thb

monthly = load("pnl_monthly").assign(month=lambda d: month_labels(d["month"]))
sku = load("pnl_sku").assign(sku=lambda d: d["sku"].map(nice)).fillna({"action": ""})
kitchen = load("pnl_kitchen").assign(kitchen=lambda d: d["kitchen"].map(nice)).fillna({"action": ""})
platform = load("pnl_platform").assign(platform=lambda d: d["platform"].map({"LM": "LINE MAN", "GB": "Grab"}))
gp_by_sku = load("chart_gp_by_sku").assign(month=lambda d: month_labels(d["month"]))
kitchen_op = load("chart_kitchen_operating").assign(month=lambda d: month_labels(d["month"]))

fy = monthly.drop(columns="month").sum()
margin = fy.gross_profit / fy.gross_revenue
budget_margin = fy.budget_gross_profit_thb / fy.budget_revenue_thb
# Budget bridge: GP gap = fewer sales at the budget's margin + thinner margin on actual sales
volume_effect = (fy.gross_revenue - fy.budget_revenue_thb) * budget_margin
margin_effect = fy.gross_revenue * (margin - budget_margin)
assert abs(volume_effect + margin_effect - fy.gp_vs_budget) < 1, "bridge doesn't add up"
monthly["margin"] = monthly["gross_profit"] / monthly["gross_revenue"] * 100


def ok_table(df: pd.DataFrame):
    """'OK?' = Yes (green) when the row has no flag, No (red) when it has one. 'action' holds the reason."""
    flagged = df["action"].fillna("").astype(str).str.strip().ne("")  # blank, missing or spaces = no flag
    df = df.assign(ok=flagged.map({True: "No", False: "Yes"}))
    df = df[[c for c in df.columns if c not in ("ok", "action")] + ["ok", "action"]]
    return df.style.map(lambda v: f"color: {'#DC2626' if v == 'No' else '#16A34A'}; font-weight: 600", subset=["ok"])


OK_COLUMNS = {"ok": st.column_config.TextColumn("OK?"),
              "action": st.column_config.TextColumn("Why not", width="large")}

# ---- 1. The P&L ---------------------------------------------------------------------
st.subheader("1. Where does the revenue go?", anchor=False)
# (name, THB, kind). kind: total = a subtotal line; variable = rises with every cup; fixed = same every month
lines = [("Revenue", fy.gross_revenue, "total"),
         ("Commission", -fy.commission, "variable"), ("Fruit", -fy.fruit, "variable"),
         ("Packaging", -fy.packaging, "variable"), ("Labor per cup", -fy.labor, "variable"),
         ("Waste", -fy.waste, "variable"),
         ("Gross profit", fy.gross_profit, "total"),
         ("Overhead (rent, utilities, base staff)", -fy.overhead, "fixed"),
         ("Operating profit", fy.operating_profit, "total")]
pct = {name: amount / fy.gross_revenue * 100 for name, amount, _ in lines}
variable_pct = -sum(pct[n] for n, _, k in lines if k == "variable")
st.markdown(
    f"**Revenue 100% - variable costs {variable_pct:.1f}% = gross profit {pct['Gross profit']:.1f}%.**  \n"
    f"**Gross profit - fixed costs {-pct['Overhead (rent, utilities, base staff)']:.1f}% = operating profit "
    f"{pct['Operating profit']:.1f}%.**\n\n"
    "- **Variable costs** rise with every cup sold: platform commission, fruit, packaging, the labor to make each "
    "cup & waste. What's left is gross profit, which is what one more cup earns. Promos and prices are judged "
    "here.\n"
    "- **Fixed costs** are each kitchen's overhead, the same every month however many cups it sells: rent, "
    "utilities and the base staff needed to stay open. A kitchen's gross profit has to cover them.\n\n"
    f"Commission is the biggest single cost ({-pct['Commission']:.1f}%), ahead of fruit ({-pct['Fruit']:.1f}%). "
    f"Overhead is slightly bigger than gross profit, so the year ends with an operating loss of "
    f"{thb(-fy.operating_profit)}.")

level, rows = 0.0, []
for name, amount, kind in lines:
    p_ = pct[name]
    # Floating bar: an invisible base lifts each cost to where the running total stands.
    # 0 (not None) in unused columns: missing values break ECharts stacks.
    rows.append({"line": f"{name}  {p_:+.1f}%" if kind != "total" else f"{name}  {p_:.1f}%",
                 "base": 0.0 if kind == "total" else level + p_,
                 "Revenue / profit": p_ if kind == "total" else 0.0,
                 "Variable cost": -p_ if kind == "variable" else 0.0,
                 "Fixed cost": -p_ if kind == "fixed" else 0.0})
    level = p_ if kind == "total" else level + p_
assert abs(level - pct["Operating profit"]) < 0.01, "P&L lines don't add up to operating profit"
waterfall = pd.DataFrame(rows)

left, right = st.columns([3, 2])
with left, st.container(border=True, height="stretch"):
    st.markdown("**Full-year P&L as % of revenue, Sep 2025 - Aug 2026**")
    st.caption("Read top to bottom: each cost bar takes its slice off what's left above it.")
    stack = {"stack": "pnl", "stackStrategy": "all"}  # 'all': the overhead step crosses zero
    st.echarts_chart(
        {
            "legend": {"data": ["Revenue / profit", "Variable cost", "Fixed cost"]},  # invisible base left out
            "tooltip": {"trigger": "item", "valueFormatter": "%.1f%%"},
            "grid": {"left": 10, "right": 20, "containLabel": True},
            "dataset": {"source": waterfall},
            "yAxis": {"type": "category", "inverse": True},
            "xAxis": {"type": "value", "max": 100, "axisLabel": {"formatter": "%d%%"}},
            "series": [
                {"type": "bar", "name": "base", "encode": {"y": "line", "x": "base"}, "silent": True,
                 "itemStyle": {"color": "transparent"}, "tooltip": {"show": False}, **stack},
                *({"type": "bar", "name": s, "encode": {"y": "line", "x": s}, **stack}
                  for s in ["Revenue / profit", "Variable cost", "Fixed cost"]),
            ],
        },
        height=400,
        alt="Waterfall as % of revenue: variable costs take 75.5% leaving 24.5% gross profit, then fixed overhead of "
            "25.8% takes it to a 1.3% operating loss",
    )
with right, st.container(border=True, height="stretch"):
    st.markdown("**P&L statement**")
    st.dataframe(
        pd.DataFrame({"Line": [n for n, _, _ in lines],
                      "Type": [{"total": "", "variable": "Variable", "fixed": "Fixed"}[k] for _, _, k in lines],
                      "% of revenue": [pct[n] for n, _, _ in lines], "THB": [a for _, a, _ in lines]}),
        hide_index=True,
        column_config={"THB": st.column_config.NumberColumn(format=MONEY),
                       "% of revenue": st.column_config.NumberColumn(format="%.1f%%")},
        alt="Full-year P&L statement with each line's type and share of revenue",
    )

# ---- 2. Budget ----------------------------------------------------------------------
st.subheader("2. How did we do against budget?", anchor=False)
late = monthly["margin"].tail(3)
st.markdown(
    f"**Revenue was only {abs(fy.rev_vs_budget) / fy.budget_revenue_thb:.0%} short of budget, but gross profit was "
    f"{abs(fy.gp_vs_budget) / fy.budget_gross_profit_thb:.0%} short. Most of the miss is each sale keeping less "
    f"profit, not fewer cups sold.** The budget plans a {budget_margin:.1%} gross margin (฿0.7M profit on ฿2.7M "
    f"revenue a month). The year made {margin:.1%}, and only {late.min():.0f}-{late.max():.0f}% in Jun-Aug, when "
    "Passion Fruit's fruit cost jumped and Mixed Berry was losing money.")
c1, c2, c3 = st.columns(3)
c1.metric("Gross profit vs budget", thb(fy.gp_vs_budget), border=True,
          help=f"{thb(fy.gross_profit)} actual vs {thb(fy.budget_gross_profit_thb)} budget.")
c2.metric("...because fewer cups sold", thb(volume_effect), border=True,
          help=f"Revenue shortfall x the budget's {budget_margin:.1%} margin.")
c3.metric("...because each sale kept less", thb(margin_effect), border=True,
          help=f"Actual revenue x ({margin:.1%} actual - {budget_margin:.1%} budget margin).")

left, right = st.columns(2)
with left, st.container(border=True, height="stretch"):
    st.markdown("**Gross profit beat the flat budget only in Mar-May**")
    st.caption("Monthly gross profit, actual vs budget. The budget is the same every month, but demand is seasonal.")
    series_chart(monthly[["month", "gross_profit", "budget_gross_profit_thb"]]
                 .rename(columns={"gross_profit": "Actual", "budget_gross_profit_thb": "Budget"}),
                 "month", alt="Monthly gross profit vs a flat budget: above it only in March to May")
with right, st.container(border=True, height="stretch"):
    st.markdown("**Sep-Feb missed on volume, not cost. From March, each sale kept less than planned**")
    st.caption(f"Gross margin (gross profit as % of revenue), by month. The budget plans {budget_margin:.1%} "
               "(฿0.7M profit on ฿2.7M revenue a month). Busy or quiet months don't change a percentage, so the season "
               "drops out and only price & cost problems show up here.")
    series_chart(monthly[["month", "margin"]].assign(budget=budget_margin * 100)
                 .rename(columns={"margin": "Actual", "budget": "Budget"}),
                 "month", fmt="%.1f%%", alt="Gross margin by month: above the budget's 25.9% "
                                          "from September to February, below it from March, lowest June to August")

# ---- 3. Items -----------------------------------------------------------------------
st.subheader("3. How is each item doing?", anchor=False)
act = sku[sku["action"] != ""]
fine = sku.loc[sku["action"] == "", "gp_margin_%"]
st.markdown(f"**{' and '.join(act['sku'])} are not OK.** " + " ".join(
    f"{name} ({m:.1f}% margin): {why.lower()}." for name, why, m in zip(act["sku"], act["action"], act["gp_margin_%"]))
    + f" The other items make {fine.min():.0f}-{fine.max():.0f}%.")
left, right = st.columns(2)
with left, st.container(border=True, height="stretch"):
    st.markdown("**Mixed Berry is the only item losing money**")
    st.caption("Monthly gross profit by item.")
    series_chart(gp_by_sku, "month", alt="Monthly gross profit by item: Mixed Berry is below zero in recent months")
with right, st.container(border=True, height="stretch"):
    st.dataframe(
        ok_table(sku[["sku", "gross_profit", "gp_margin_%", "waste_%_of_rev", "gp_last3m", "action"]]),
        hide_index=True,
        column_config={"sku": "Item", "gross_profit": st.column_config.NumberColumn("Gross profit", format=MONEY),
                       "gp_margin_%": st.column_config.NumberColumn("Margin", format="%.1f%%"),
                       "waste_%_of_rev": st.column_config.NumberColumn("Waste % of revenue", format="%.1f%%"),
                       "gp_last3m": st.column_config.NumberColumn("GP last 3 months", format=MONEY),
                       **OK_COLUMNS},
        alt="Gross profit, margin and waste by item, with OK yes or no and the reason when it is no",
    )

# ---- 4. Kitchens --------------------------------------------------------------------
st.subheader("4. How is each kitchen doing?", anchor=False)
lad = kitchen.set_index("kitchen").loc["BKK Ladprao"]
others = kitchen[kitchen["kitchen"] != "BKK Ladprao"]["waste_%_of_rev"]
st.markdown(f"**Both Bangkok kitchens lose money once their own overhead is paid.** Ladprao would need "
            f"{lad['gp_needed_to_breakeven_%']:.0f}% more gross profit to break even, too big a gap for pricing or "
            f"waste fixes alone. It also wastes {lad['waste_%_of_rev']:.1f}% of revenue against "
            f"about {others.mean():.1f}% elsewhere. Both Pattaya kitchens are profitable.")
left, right = st.columns(2)
with left, st.container(border=True, height="stretch"):
    st.markdown("**Ladprao loses money every month**")
    st.caption("Monthly operating profit by kitchen, after its own overhead.")
    series_chart(kitchen_op, "month", alt="Monthly operating profit by kitchen: Ladprao is below zero every month")
with right, st.container(border=True, height="stretch"):
    st.dataframe(
        ok_table(kitchen[["kitchen", "gross_profit", "overhead_year", "operating_profit", "waste_%_of_rev",
                          "action"]]),
        hide_index=True,
        column_config={"kitchen": "Kitchen", "gross_profit": st.column_config.NumberColumn("Gross profit", format=MONEY),
                       "overhead_year": st.column_config.NumberColumn("Overhead", format=MONEY),
                       "operating_profit": st.column_config.NumberColumn("Operating profit", format=MONEY),
                       "waste_%_of_rev": st.column_config.NumberColumn("Waste % of revenue", format="%.1f%%"),
                       **OK_COLUMNS},
        alt="Operating profit by kitchen after overhead, with OK yes or no and the reason when it is no",
    )

# ---- 5. Platforms -------------------------------------------------------------------
st.subheader("5. Does the platform matter?", anchor=False)
gp_cup = platform.set_index("platform")["gp_per_cup"]
st.markdown(f"**Yes. A Grab cup earns ฿{gp_cup['Grab'] - gp_cup['LINE MAN']:.1f} more than a LINE MAN cup**, "
            "because Grab charges 24% commission against LINE MAN's 30%. LINE MAN still carries "
            f"{platform.set_index('platform').loc['LINE MAN', 'cup_share_%']:.0f}% of cups.")
st.dataframe(
    platform,
    hide_index=True,
    column_config={"platform": "Platform", "units_sold": st.column_config.NumberColumn("Cups", format="%,d"),
                   "gross_revenue_thb": st.column_config.NumberColumn("Revenue", format=MONEY),
                   "gp": st.column_config.NumberColumn("Gross profit (before waste)", format=MONEY),
                   "gp_per_cup": st.column_config.NumberColumn("GP per cup", format="฿%.1f"),
                   "cup_share_%": st.column_config.NumberColumn("Share of cups", format="%.0f%%")},
    alt="Cups, revenue and gross profit per cup by platform",
)

with st.expander("Monthly P&L detail", icon=":material/table:"):
    cols = ["month", "cups", "gross_revenue", "commission", "fruit", "packaging", "labor", "waste", "gross_profit",
            "budget_gross_profit_thb", "gp_vs_budget", "overhead", "operating_profit"]
    st.dataframe(
        monthly[cols], hide_index=True,
        column_config={"month": st.column_config.TextColumn("Month", pinned=True),
                       "cups": st.column_config.NumberColumn("Cups", format="%,d"),
                       **{c: st.column_config.NumberColumn(c.replace("_", " ").replace("thb", "").strip().capitalize(),
                                                           format=MONEY) for c in cols[2:]}},
        alt="Monthly P&L lines and gross profit vs budget, Sep 2025 to Aug 2026",
    )
