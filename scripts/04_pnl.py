"""04_pnl.py - Build a monthly P&L from the raw data and compare it with the budget.

P&L lines (per month, SKU, kitchen):
    Gross revenue (what customers paid)
  - Platform commission                 = Net revenue
  - Fruit, packaging, labor (per cup)
  - Waste (cups made but thrown away)   = Gross profit   <- compared with budget
  - Kitchen overhead (fixed, monthly)   = Operating profit

Reads data/orders_clean.parquet (run 01_clean.py first) and the workbook.
Outputs: data/pnl_*.csv and data/chart_*.csv (charts are drawn in app.py)
"""
from pathlib import Path

import pandas as pd

# ---- Config -------------------------------------------------------------
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
XLSX_NAME = "FruitBlend24_Intern_Case_Data.xlsx"
PATH = next((p for p in [HERE / XLSX_NAME, HERE.parent / XLSX_NAME] if p.exists()), None)
assert PATH is not None, f"Can't find {XLSX_NAME} in {HERE} or {ROOT}"
pd.set_option("display.width", 200)
pd.set_option("display.float_format", "{:,.0f}".format)

df = pd.read_parquet(ROOT / "data" / "orders_clean.parquet")
sheets = pd.read_excel(PATH, sheet_name=["platform_commission_rate", "weekly_fruit_cost",
                                         "cost_assumptions", "monthly_budget"])

# ---- 1. Cost tables --------------------------------------------------------
commission = sheets["platform_commission_rate"].set_index("platform_code")["commission_rate"]

ca = sheets["cost_assumptions"]
unit_costs = ca.iloc[:5][["sku", "packaging_cost_per_cup_thb", "labor_cost_per_cup_thb"]]
unit_costs = unit_costs.astype({"packaging_cost_per_cup_thb": float, "labor_cost_per_cup_thb": float})

# Overhead is the second table in cost_assumptions: header row is where column 0 == "kitchen"
hdr = ca.index[ca.iloc[:, 0] == "kitchen"][0]
overhead = ca.iloc[hdr + 1:, :2].dropna()
overhead.columns = ["kitchen", "overhead_thb"]
overhead["overhead_thb"] = overhead["overhead_thb"].astype(float)
print("Monthly overhead per kitchen:\n", overhead.to_string(index=False), "\n")

fruit = sheets["weekly_fruit_cost"].copy()
fruit["week_start"] = pd.to_datetime(fruit["week_start"])

# ---- 2. Line-level revenue and variable cost -------------------------------
df["commission_thb"] = df["gross_revenue_thb"] * df["platform"].map(commission)
df["week_start"] = df["date"] - pd.to_timedelta(df["date"].dt.weekday, unit="D")
df = df.merge(fruit, on=["week_start", "sku"], how="left").merge(unit_costs, on="sku", how="left")

# ASSUMPTION: Mixed Berry's fruit-cost rows start the week of 2 Mar 2026, but it first
# sold on Sun 1 Mar.
missing = df["fruit_cost_per_cup_thb"].isna()
print(f"Rows with no fruit-cost week (backfilled from next week): {missing.sum()} "
      f"({df.loc[missing, 'sku'].unique().tolist()})\n")
df["fruit_cost_per_cup_thb"] = df.groupby("sku")["fruit_cost_per_cup_thb"].transform(lambda s: s.bfill())

df["fruit_thb"] = df["units_sold"] * df["fruit_cost_per_cup_thb"]
df["packaging_thb"] = df["units_sold"] * df["packaging_cost_per_cup_thb"]
df["labor_thb"] = df["units_sold"] * df["labor_cost_per_cup_thb"]
df["month"] = df["date"].dt.to_period("M").dt.to_timestamp()

# ---- 3. Aggregate to month x kitchen x SKU ---------------------------------
keys = ["month", "kitchen", "sku"]
pnl = df.groupby(keys).agg(
    cups=("units_sold", "sum"),
    gross_revenue=("gross_revenue_thb", "sum"),
    commission=("commission_thb", "sum"),
    fruit=("fruit_thb", "sum"),
    packaging=("packaging_thb", "sum"),
    labor=("labor_thb", "sum"),
).reset_index()

# Waste.
# waste_clean has the 4 launch-day Mixed Berry costs filled in (raw sheet has NaN -> silently 0)
waste = pd.read_parquet(ROOT / "data" / "waste_clean.parquet")
waste["month"] = waste["date"].dt.to_period("M").dt.to_timestamp()
waste = waste.groupby(keys)["est_waste_cost_thb"].sum().rename("waste").reset_index()
pnl = pnl.merge(waste, on=keys, how="left").fillna({"waste": 0})

pnl["net_revenue"] = pnl["gross_revenue"] - pnl["commission"]
pnl["gross_profit"] = pnl["net_revenue"] - pnl[["fruit", "packaging", "labor", "waste"]].sum(axis=1)
pnl["gp_margin_%"] = pnl["gross_profit"] / pnl["gross_revenue"] * 100

LINES = ["cups", "gross_revenue", "commission", "net_revenue", "fruit", "packaging",
         "labor", "waste", "gross_profit"]

# ---- 4. Company monthly P&L vs budget ---------------------------------------
monthly = pnl.groupby("month")[LINES].sum()
monthly["overhead"] = overhead["overhead_thb"].sum()
monthly["operating_profit"] = monthly["gross_profit"] - monthly["overhead"]

budget = sheets["monthly_budget"].copy()
budget["month"] = pd.to_datetime(budget["month"])
budget = budget.set_index("month")[["budget_revenue_thb", "budget_gross_profit_thb"]]
monthly = monthly.join(budget)
monthly["rev_vs_budget"] = monthly["gross_revenue"] - monthly["budget_revenue_thb"]
monthly["gp_vs_budget"] = monthly["gross_profit"] - monthly["budget_gross_profit_thb"]

print("Monthly P&L vs budget (THB):")
show = ["cups", "gross_revenue", "budget_revenue_thb", "rev_vs_budget",
        "gross_profit", "budget_gross_profit_thb", "gp_vs_budget", "operating_profit"]
print(monthly[show].to_string(), "\n")
tot = monthly[show].sum()
print(f"FY total: revenue {tot.gross_revenue:,.0f} vs budget {tot.budget_revenue_thb:,.0f} "
      f"({tot.rev_vs_budget:+,.0f}); gross profit {tot.gross_profit:,.0f} vs budget "
      f"{tot.budget_gross_profit_thb:,.0f} ({tot.gp_vs_budget:+,.0f}); "
      f"operating profit {tot.operating_profit:,.0f}\n")

# ---- 5. By SKU and by kitchen ------------------------------------------------
def summarise(group_col):
    t = pnl.groupby(group_col)[LINES].sum()
    t["gp_per_cup"] = t["gross_profit"] / t["cups"]
    t["gp_margin_%"] = t["gross_profit"] / t["gross_revenue"] * 100
    t["waste_%_of_rev"] = t["waste"] / t["gross_revenue"] * 100
    return t

by_sku = summarise("sku")
print("By SKU (full year; Mixed Berry from Mar 2026):")
print(by_sku[["cups", "gross_revenue", "gross_profit", "gp_per_cup", "gp_margin_%", "waste_%_of_rev"]]
      .sort_values("gross_profit").to_string(float_format="{:,.1f}".format), "\n")

by_kitchen = summarise("kitchen").join(overhead.set_index("kitchen")["overhead_thb"] * 12)
by_kitchen = by_kitchen.rename(columns={"overhead_thb": "overhead_year"})
by_kitchen["operating_profit"] = by_kitchen["gross_profit"] - by_kitchen["overhead_year"]
print("By kitchen (full year, after 12 months of overhead):")
print(by_kitchen[["cups", "gross_revenue", "gross_profit", "overhead_year", "operating_profit", "gp_margin_%"]]
      .sort_values("operating_profit").to_string(float_format="{:,.1f}".format), "\n")

# Kitchens: how many months did each one lose money after its own overhead?
km = pnl.groupby(["month", "kitchen"])["gross_profit"].sum().reset_index().merge(overhead, on="kitchen")
km["operating_profit"] = km["gross_profit"] - km["overhead_thb"]
print("Loss-making months per kitchen:")
print((km["operating_profit"] < 0).groupby(km["kitchen"]).sum().to_string(), "\n")

# Platform: LM charges 30% vs GB 24%.
plat = df.assign(gp=df["gross_revenue_thb"] - df["commission_thb"] - df["fruit_thb"]
                 - df["packaging_thb"] - df["labor_thb"]).groupby("platform")[["units_sold", "gross_revenue_thb", "gp"]].sum()
plat["gp_per_cup"] = plat["gp"] / plat["units_sold"]
plat["cup_share_%"] = plat["units_sold"] / plat["units_sold"].sum() * 100
print("By platform (GP before waste):")
print(plat.to_string(float_format="{:,.1f}".format))
gap = plat.loc["GB", "gp_per_cup"] - plat.loc["LM", "gp_per_cup"]
print(f"Each cup moved LM -> GB adds ~{gap:.1f} THB; moving 10% of LM cups = "
      f"{gap * 0.1 * plat.loc['LM', 'units_sold']:,.0f} THB/year\n")

# ---- 6. Which items / kitchens need action? -----------------------------------
# Rule (stated so it can be challenged): flag an SKU whose GP margin is below the
# company average by >5 pts or whose last-3-month GP is negative; flag a kitchen whose
# full-year operating profit is negative.
co_margin = monthly["gross_profit"].sum() / monthly["gross_revenue"].sum() * 100
last3 = pnl[pnl["month"] >= pnl["month"].max() - pd.DateOffset(months=2)]
by_sku["gp_last3m"] = last3.groupby("sku")["gross_profit"].sum()
# action = the plain reason to act, "" when the item is fine
by_sku["action"] = by_sku.apply(lambda r: " & ".join(why for why, hit in [
    ("Losing money in the last 3 months", r["gp_last3m"] < 0),
    (f"margin {co_margin - r['gp_margin_%']:.0f}% below average", r["gp_margin_%"] < co_margin - 5)] if hit), axis=1)
by_sku["action"] = by_sku["action"].str[:1].str.upper() + by_sku["action"].str[1:]  # capital first letter only
print(f"Company GP margin {co_margin:.1f}%. SKU action list:")
print(by_sku[["gross_profit", "gp_margin_%", "waste_%_of_rev", "gp_last3m", "action"]]
      .sort_values("gp_margin_%").to_string(float_format="{:,.1f}".format), "\n")

by_kitchen["gp_needed_to_breakeven_%"] = (by_kitchen["overhead_year"] / by_kitchen["gross_profit"] - 1) * 100
by_kitchen["action"] = [f"Operating loss: needs +{n:.0f}% gross profit to cover overhead" if n > 0 else ""
                        for n in by_kitchen["gp_needed_to_breakeven_%"]]
print("Kitchen action list (GP needed = extra gross profit to cover overhead):")
print(by_kitchen[["gross_profit", "overhead_year", "operating_profit", "waste_%_of_rev",
                  "gp_needed_to_breakeven_%", "action"]]
      .sort_values("operating_profit").to_string(float_format="{:,.1f}".format), "\n")

# ---- 7. Save (charts are drawn in app.py from these files) ----------------------
monthly.to_csv(ROOT / "data" / "pnl_monthly.csv")
by_sku.to_csv(ROOT / "data" / "pnl_sku.csv")
by_kitchen.to_csv(ROOT / "data" / "pnl_kitchen.csv")
plat.to_csv(ROOT / "data" / "pnl_platform.csv")
pnl.pivot_table(index="month", columns="sku", values="gross_profit", aggfunc="sum").round(0) \
    .to_csv(ROOT / "data" / "chart_gp_by_sku.csv")
km.pivot(index="month", columns="kitchen", values="operating_profit").round(0) \
    .to_csv(ROOT / "data" / "chart_kitchen_operating.csv")

# ---- Caveat ------------------------------------------------------------------
# The budget is a FLAT 2.7M revenue / 0.7M GP every month (see its note column). Demand
# is seasonal and fruit costs move weekly, so "below budget" in a low month can be
# seasonality, not a performance problem. Judge the full-year total, and in the deck
# suggest a seasonal budget (e.g. last year's monthly share x annual target).
