"""05_inventory.py - Ordering approach and a 3-month outlook (Sep-Nov 2026): inventory + P&L.

Sections:
  1. Backtest: would prepping cups to a daily forecast beat what kitchens do today?
  2. Ordering approach: weekly fruit order = rolling forecast x (1 + waste allowance)
  3. Forecast cups Sep-Nov 2026 (seasonal naive: same month last year; Mixed Berry at Aug run-rate)
  4. P&L as-is vs plan (reprice Passion Fruit, delist Mixed Berry, stop losing promos)
  5. Inventory plan (cups to prep, weekly fruit order, fruit budget)

Reads data/*.parquet from 01, data/pricing_by_sku.csv from 02, data/promo_summary.csv from 03.
Outputs: data/inventory_plan.csv, data/outlook_*.csv and data/chart_outlook.csv (drawn in app.py)
"""
from pathlib import Path

import pandas as pd

# ---- Config -------------------------------------------------------------
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent  # repo root: workbook and data/ live here
XLSX_NAME = "FruitBlend24_Intern_Case_Data.xlsx"
PATH = next((p for p in [HERE / XLSX_NAME, ROOT / XLSX_NAME] if p.exists()), None)
assert PATH is not None, f"Can't find {XLSX_NAME} in {HERE} or {ROOT}"
pd.set_option("display.width", 220)

HORIZON = pd.period_range("2026-09", periods=3, freq="M")
RECENT_FROM = "2026-06-01"  # last 3 months = "today's" waste rates and the backtest window
STOP_PROMOS = ["RC101", "RC103"]  # verdict from 03_promo; RC102 kept (new-user acquisition)

orders = pd.read_parquet(ROOT / "data" / "orders_clean.parquet")
waste = pd.read_parquet(ROOT / "data" / "waste_clean.parquet")
pricing = pd.read_csv(ROOT / "data" / "pricing_by_sku.csv", index_col="sku")
promo_summary = pd.read_csv(ROOT / "data" / "promo_summary.csv")
sheets = pd.read_excel(PATH, sheet_name=["weekly_fruit_cost", "cost_assumptions", "platform_commission_rate"])

ca = sheets["cost_assumptions"]
unit = ca.iloc[:5].set_index("sku")[["packaging_cost_per_cup_thb", "labor_cost_per_cup_thb", "base_price_thb"]].astype(float)
hdr = ca.index[ca.iloc[:, 0] == "kitchen"][0]
overhead = ca.iloc[hdr + 1:, :2].dropna().set_index(ca.columns[0]).iloc[:, 0].astype(float).rename("overhead")
commission = sheets["platform_commission_rate"].set_index("platform_code")["commission_rate"]
fruit = sheets["weekly_fruit_cost"].sort_values("week_start")
fruit_now = fruit.groupby("sku")["fruit_cost_per_cup_thb"].apply(lambda s: s.tail(4).mean())

orders["month"] = orders["date"].dt.to_period("M")
orders["commission_thb"] = orders["gross_revenue_thb"] * orders["platform"].map(commission)

# ---- 1. Daily sold vs wasted, and the backtest ---------------------------
daily = (orders.groupby(["date", "kitchen", "sku"])["units_sold"].sum().rename("sold").reset_index()
         .merge(waste, on=["date", "kitchen", "sku"], how="left")
         .fillna({"units_wasted": 0, "est_waste_cost_thb": 0}))
daily["dow"] = daily["date"].dt.weekday
daily = daily.sort_values("date")

# Forecast = mean of the last 4 same weekdays (no look-ahead); error spread from the last 8.
grp = ["kitchen", "sku", "dow"]
daily["fc"] = daily.groupby(grp)["sold"].transform(lambda s: s.shift(1).rolling(4, min_periods=3).mean())
daily["err"] = daily["sold"] - daily["fc"]
daily["sd"] = daily.groupby(grp)["err"].transform(lambda s: s.shift(1).rolling(8, min_periods=4).std())

recent = daily[daily["date"] >= RECENT_FROM]
unit_waste_cost = recent.groupby("sku")["est_waste_cost_thb"].sum() / recent.groupby("sku")["units_wasted"].sum()
margin_now = pricing["margin_per_cup_recent"].clip(lower=0)  # a lost sale of a loss-making cup costs nothing

bt = recent.dropna(subset=["fc", "sd"])
rows = []
for z in [0.0, 0.5, 1.0]:  # prep = forecast + z x error spread
    prep = bt["fc"] + z * bt["sd"]
    over, short = (prep - bt["sold"]).clip(lower=0), (bt["sold"] - prep).clip(lower=0)
    cost = over * bt["sku"].map(unit_waste_cost) + short * bt["sku"].map(margin_now)
    rows.append({"rule": f"prep = forecast + {z} sd", "waste_cups": over.sum(), "lost_cups": short.sum(),
                 "cost_thb": cost.sum()})
rows.append({"rule": "actual (today)", "waste_cups": bt["units_wasted"].sum(), "lost_cups": 0,
             "cost_thb": bt["est_waste_cost_thb"].sum()})
backtest = pd.DataFrame(rows).set_index("rule")
mape = (bt["err"].abs() / bt["sold"]).groupby(bt["sku"]).mean() * 100
print(f"Daily forecast error (MAPE %, Jun-Aug 2026): {mape.round(1).to_dict()}")
print("Backtest Jun-Aug 2026: waste + lost margin (THB)")
print(backtest.round(0).to_string(), "\n")
best = backtest["cost_thb"].idxmin()
print(f"-> Cheapest: '{best}'. A day-ahead cup forecast is too noisy to prep cups to; keep cups "
      "made-to-order and use the forecast for weekly FRUIT orders instead.\n" if best == "actual (today)"
      else f"-> '{best}' beats today's practice; use it for daily prep.\n")

# ---- 2. Waste allowance per kitchen x SKU (today's rate) --------------------
rate = recent.groupby(["kitchen", "sku"])[["sold", "units_wasted", "est_waste_cost_thb"]].sum()
rate["waste_per_cup"] = rate["units_wasted"] / rate["sold"]
core = rate.index.get_level_values("sku") != "MixedBerryPremium"
core_rate = rate.loc[core, "units_wasted"].sum() / rate.loc[core, "sold"].sum()
print("Waste cups per cup sold, Jun-Aug 2026:")
print((rate["waste_per_cup"].unstack() * 100).round(1).to_string())
print(f"Core-menu average: {core_rate:.1%}. Mixed Berry wastes ~5x more per cup sold.\n")

# ---- 3. Forecast cups Sep-Nov 2026 ------------------------------------------
# Core SKUs: same month last year.
ly = orders[orders["month"].isin(HORIZON - 12)]
fc = ly.groupby(["month", "kitchen", "sku"]).agg(
    cups=("units_sold", "sum"), rev=("gross_revenue_thb", "sum"), comm=("commission_thb", "sum")).reset_index()
fc["month"] = fc["month"] + 12

# Growth check: is the business bigger now than a year ago? (core SKUs, cups/day)
core_orders = orders[orders["sku"] != "MixedBerryPremium"]
per_day = core_orders.groupby("month")["units_sold"].sum() / core_orders.groupby("month")["date"].nunique()
growth = per_day[pd.Period("2026-08")] / per_day[pd.Period("2025-09")]
print(f"Core cups/day Aug 2026 vs Sep 2025: {growth:.2f}x -> no clear growth trend; forecast uses 1.0x\n")

# Mixed Berry has no last year: hold its August run-rate.
mb = orders[(orders["sku"] == "MixedBerryPremium") & (orders["month"] == pd.Period("2026-08"))]
mb_day = mb.groupby("kitchen").agg(cups=("units_sold", "sum"), rev=("gross_revenue_thb", "sum"),
                                   comm=("commission_thb", "sum")) / mb["date"].nunique()
mb_fc = pd.concat([mb_day.mul(m.days_in_month).assign(month=m, sku="MixedBerryPremium") for m in HORIZON])
fc = pd.concat([fc, mb_fc.reset_index()], ignore_index=True)

# ---- 4. P&L: as-is vs plan ---------------------------------------------------
# Per-cup economics: realised price and commission from the same base period (keeps the
# promo/platform mix), fruit at today's cost, waste at today's rate per kitchen x SKU.
fc["rev_pc"], fc["comm_pc"] = fc["rev"] / fc["cups"], fc["comm"] / fc["cups"]
fc = fc.join(unit, on="sku").join(fruit_now.rename("fruit_pc"), on="sku")
fc = fc.join((rate["est_waste_cost_thb"] / rate["sold"]).rename("waste_pc"), on=["kitchen", "sku"])
fc["waste_rate"] = fc.set_index(["kitchen", "sku"]).index.map(rate["waste_per_cup"])


def gross_profit(f):
    var = f["fruit_pc"] + f["packaging_cost_per_cup_thb"] + f["labor_cost_per_cup_thb"] + f["waste_pc"]
    return f["cups"] * (f["rev_pc"] - f["comm_pc"] - var)


def reprice(f, sku):
    """New price = 02's 'price to hold margin %'; cups change by 02's elasticity estimate."""
    f = f.copy()
    m = f["sku"] == sku
    f.loc[m, ["rev_pc", "comm_pc"]] *= pricing.loc[sku, "price_to_hold_margin_%"] / unit.loc[sku, "base_price_thb"]
    f.loc[m, "cups"] *= 1 + pricing.loc[sku, "cups_change_at_hold_price_%"] / 100
    return f


asis = fc.assign(gp=gross_profit(fc))
levers = {}

plan = reprice(asis, "PassionFruit")
levers["Reprice Passion Fruit"] = gross_profit(plan).sum() - asis["gp"].sum()
plan["gp"] = gross_profit(plan)

# Mixed Berry: delist. The fix stays as an upside scenario below for comparison.
mb_fix = reprice(plan, "MixedBerryPremium")
is_mb = mb_fix["sku"] == "MixedBerryPremium"
mb_fix.loc[is_mb, "waste_pc"] = core_rate * mb_fix.loc[is_mb, "sku"].map(unit_waste_cost)
mb_fix.loc[is_mb, "waste_rate"] = core_rate
mb_fix_gp = gross_profit(mb_fix)[is_mb].sum()
mb_now_gp = plan.loc[plan["sku"] == "MixedBerryPremium", "gp"].sum()
print(f"Mixed Berry, 3 months GP: as-is {mb_now_gp:,.0f} | delist 0 (assumes no customer switches to another "
      f"SKU) | upside if reprice + waste to core rate both work {mb_fix_gp:,.0f}")
plan = plan[plan["sku"] != "MixedBerryPremium"].copy()
plan["gp"] = gross_profit(plan)
levers["Delist Mixed Berry"] = plan["gp"].sum() - asis["gp"].sum() - levers["Reprice Passion Fruit"]

# Waste target: every kitchen orders and wastes like the best kitchen does today for that item.
best = rate["waste_per_cup"].groupby("sku").min()
target = plan["sku"].map(best)
gp_before = plan["gp"].sum()
waste_cost_before = (plan["cups"] * plan["waste_pc"]).sum()
plan["waste_pc"] *= target / plan["waste_rate"]  # same cost per wasted cup, fewer wasted cups
plan["waste_rate"] = target
plan["gp"] = gross_profit(plan)
levers["Waste down to best kitchen's rate"] = plan["gp"].sum() - gp_before
waste_cost_after = (plan["cups"] * plan["waste_pc"]).sum()

# Promos: avoid last year's per-day loss on the same number of RC101/RC103 days.
# shortcut: assumes Sep-Nov promo days lose the yearly average per day; refine with a per-month 03 run if a promo gets borderline
promo_days_ly = (ly[ly["promo"].isin(STOP_PROMOS)].groupby(["month", "platform", "promo"])["date"].nunique()
                 .rename("days").reset_index())
loss_pd = promo_summary.set_index(["platform", "promo"]).eval("incremental_profit_thb / promo_days").rename("loss_per_day")
promo_days_ly = promo_days_ly.join(loss_pd, on=["platform", "promo"])
promo_gain = (-promo_days_ly["days"] * promo_days_ly["loss_per_day"]).groupby(promo_days_ly["month"] + 12).sum()
levers["Stop RC101 + RC103"] = promo_gain.sum()

# Workings behind each lever, for the page: before/after = qty x per-unit = total GP; adds = after - before
repriced = reprice(asis, "PassionFruit").assign(gp=lambda f: gross_profit(f))  # before the waste cut, as the lever
pf_b, pf_a = (f[f["sku"] == "PassionFruit"] for f in (asis, repriced))
mb_b = asis[asis["sku"] == "MixedBerryPremium"]
promo_days_n = promo_days_ly["days"].sum()
lever_detail = pd.DataFrame([
    ("Reprice Passion Fruit", pf_b["cups"].sum(), pf_b["gp"].sum() / pf_b["cups"].sum(), pf_b["gp"].sum(),
     pf_a["cups"].sum(), pf_a["gp"].sum() / pf_a["cups"].sum(), pf_a["gp"].sum()),
    ("Delist Mixed Berry", mb_b["cups"].sum(), mb_b["gp"].sum() / mb_b["cups"].sum(), mb_b["gp"].sum(), 0, 0, 0),
    ("Stop RC101 + RC103", promo_days_n, -promo_gain.sum() / promo_days_n, -promo_gain.sum(), 0, 0, 0),
    ("Waste down to best kitchen's rate", None, None, -waste_cost_before, None, None, -waste_cost_after),
], columns=["lever", "before_qty", "before_per", "before_gp", "after_qty", "after_per", "after_gp"]).set_index("lever")
lever_detail["adds"] = lever_detail["after_gp"] - lever_detail["before_gp"]
assert (lever_detail["adds"] - pd.Series(levers)).abs().max() < 1, "lever workings don't match the levers"
print(f"RC101/RC103 days last year Sep-Nov: {promo_days_ly.groupby('promo')['days'].sum().to_dict()}\n")

# Monthly outlook
oh = overhead.sum()
outlook = pd.DataFrame({
    "cups_asis": asis.groupby("month")["cups"].sum(),
    "revenue_asis": asis.groupby("month").apply(lambda f: (f["cups"] * f["rev_pc"]).sum()),
    "gp_asis": asis.groupby("month")["gp"].sum(),
    "cups_plan": plan.groupby("month")["cups"].sum(),
    "revenue_plan": plan.groupby("month").apply(lambda f: (f["cups"] * f["rev_pc"]).sum()),
    "gp_plan": plan.groupby("month")["gp"].sum() + promo_gain,
})
outlook["op_asis"] = outlook["gp_asis"] - oh
outlook["op_plan"] = outlook["gp_plan"] - oh
assert abs(outlook["gp_plan"].sum() - outlook["gp_asis"].sum() - sum(levers.values())) < 1, "levers don't reconcile"

print("3-month outlook (THB):")
print(outlook.to_string(float_format="{:,.0f}".format))
print(f"\nTotal: operating profit as-is {outlook['op_asis'].sum():,.0f} -> plan {outlook['op_plan'].sum():,.0f}")
print("Plan levers (3-month GP impact):")
for k, v in levers.items():
    print(f"  {k:<36} {v:+,.0f}")

# Kitchens (promo gain split by cup share).
kit = pd.DataFrame({"gp_asis": asis.groupby("kitchen")["gp"].sum(), "gp_plan": plan.groupby("kitchen")["gp"].sum()})
kit["gp_plan"] += promo_gain.sum() * plan.groupby("kitchen")["cups"].sum() / plan["cups"].sum()
kit["overhead_3m"] = overhead * 3
kit["op_asis"], kit["op_plan"] = kit["gp_asis"] - kit["overhead_3m"], kit["gp_plan"] - kit["overhead_3m"]
print("\nBy kitchen, 3 months (THB):")
print(kit.sort_values("op_plan").to_string(float_format="{:,.0f}".format), "\n")

# Extra lever: close BKK_Ladprao (loss-making all 12 months, waste rates highest on every SKU).
# Saves its overhead, loses its GP; some customers may switch to BKK_Sukhumvit.
lad = kit.loc["BKK_Ladprao"]
scenarios = {"As-is": outlook["op_asis"].sum(), "Plan": outlook["op_plan"].sum(),
             "Plan, but fix Mixed Berry instead of delisting": outlook["op_plan"].sum() + mb_fix_gp}
for moved in [0.0, 0.5]:
    gain = lad["overhead_3m"] - lad["gp_plan"] * (1 - moved)
    scenarios[f"Plan + close Ladprao ({moved:.0%} of orders move)"] = outlook["op_plan"].sum() + gain
    print(f"Close Ladprao, {moved:.0%} of its orders move to Sukhumvit: {gain:+,.0f} THB over 3 months "
          f"-> company operating profit {outlook['op_plan'].sum() + gain:,.0f}")

# Fruit-cost sensitivity.
ly_fruit = fruit.assign(month=pd.to_datetime(fruit["week_start"]).dt.to_period("M") + 12) \
    .groupby(["month", "sku"])["fruit_cost_per_cup_thb"].mean().rename("fruit_ly")
alt = asis.join(ly_fruit, on=["month", "sku"])
alt["fruit_pc"] = alt["fruit_ly"].fillna(alt["fruit_pc"])  # Mixed Berry has no last year: keep today's
print(f"Sensitivity: as-is GP with last year's fruit costs = {gross_profit(alt).sum():,.0f} "
      f"(vs {asis['gp'].sum():,.0f} at today's costs)\n")

# ---- 5. Inventory plan --------------------------------------------------------
# Ordering approach (weekly, per kitchen x SKU):
#   order cups = sum of next 7 days' forecast (mean of the last 4 same weekdays)
#                x (1 + waste allowance)  -> fruit to buy = order cups x fruit per cup
# The 3-month table below is that rule applied to the monthly forecast.
inv = plan[["month", "kitchen", "sku", "cups", "waste_rate", "fruit_pc"]].copy()
inv["cups_to_prep"] = inv["cups"] * (1 + inv["waste_rate"])
inv["weekly_order_cups"] = inv["cups_to_prep"] / inv["month"].dt.days_in_month * 7
inv["fruit_budget_thb"] = inv["cups_to_prep"] * inv["fruit_pc"]
inv = inv.round({"cups": 0, "cups_to_prep": 0, "weekly_order_cups": 0, "fruit_budget_thb": 0, "waste_rate": 3})
inv.to_csv(ROOT / "data" / "inventory_plan.csv", index=False)
outlook.to_csv(ROOT / "data" / "outlook_monthly.csv")
# For the app (app.py), so its tables and KPIs come from files, not retyped numbers
backtest.to_csv(ROOT / "data" / "prep_backtest.csv")
kit.to_csv(ROOT / "data" / "outlook_kitchen.csv")
pd.Series(levers, name="gp_impact_thb").rename_axis("lever").to_csv(ROOT / "data" / "outlook_levers.csv")
lever_detail.to_csv(ROOT / "data" / "outlook_lever_detail.csv")
pd.Series(scenarios, name="operating_profit_3m").rename_axis("scenario").to_csv(ROOT / "data" / "outlook_scenarios.csv")
rate["waste_per_cup"].unstack().to_csv(ROOT / "data" / "waste_rate_recent.csv")

print("Cups to prep per month (plan, all kitchens):")
print(inv.pivot_table(index="sku", columns="month", values="cups_to_prep", aggfunc="sum").round(0).to_string())
print("\nAverage weekly order per kitchen (cups, plan):")
print(inv.groupby(["kitchen", "sku"])["weekly_order_cups"].mean().unstack().round(0).to_string())
print(f"\nFruit budget, 3 months: {inv['fruit_budget_thb'].sum():,.0f} THB")

# ---- 6. Chart -----------------------------------------------------------------
ly_op = pd.read_csv(ROOT / "data" / "pnl_monthly.csv", parse_dates=["month"]).set_index("month")["operating_profit"]
ly_op.index = ly_op.index.to_period("M") + 12
chart = pd.DataFrame({"Last year (actual)": ly_op.reindex(HORIZON), "As-is": outlook["op_asis"],
                      "Plan": outlook["op_plan"]})
chart.index = pd.Index(chart.index.strftime("%b %Y"), name="month")
chart.round(0).to_csv(ROOT / "data" / "chart_outlook.csv")  # drawn in app.py
# The two drivers of as-is vs last year that the app names
pd.Series({"last_year_op": ly_op.reindex(HORIZON).sum(), "asis_op": outlook["op_asis"].sum(),
           "mixed_berry_gp": mb_now_gp, "fruit_cost_vs_last_year": asis["gp"].sum() - gross_profit(alt).sum()},
          name="thb").rename_axis("driver").to_csv(ROOT / "data" / "outlook_drivers.csv")

# ---- Caveats -------------------------------------------------------------------
# - Seasonal naive repeats last year's Sep-Nov, incl. its promo calendar and weather. One
#   year of history can't separate seasonality from trend; the growth check found none.
# - Waste data has no prep quantities, so the backtest treats "sold + wasted" as what was
#   prepped and assumes no orders were turned away today.
# - Repricing uses 02's elasticity from discount days; real price rises may lose more or
#   fewer cups. Roll out one SKU / one kitchen first and measure.
# - Delisting Mixed Berry assumes its buyers don't switch to other SKUs (worst case).
# - Fruit cost is held at the last 4 weeks' level; Passion Fruit and berries are volatile.
