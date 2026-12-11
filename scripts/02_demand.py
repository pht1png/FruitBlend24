"""02_demand.py - Demand patterns and a first look at whether prices are right.

Sections: hour x weekday heatmap, kitchen x hour, monthly + daily cups by SKU,
then pricing (margin per cup, price elasticity from promo days, +/-5% price test).

Reads data/orders_clean.parquet (run 01_clean.py first), plus the workbook for costs. Outputs data/pricing_by_sku.csv and data/chart_*.csv (charts are drawn in app.py).
"""
from pathlib import Path

import numpy as np
import pandas as pd

# ---- Config -------------------------------------------------------------
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent  # repo root: workbook and data/ live here
XLSX_NAME = "FruitBlend24_Intern_Case_Data.xlsx"
PATH = next((p for p in [HERE / XLSX_NAME, ROOT / XLSX_NAME] if p.exists()), None)
assert PATH is not None, f"Can't find {XLSX_NAME} in {HERE} or {ROOT}"
DATA_DIR = ROOT / "data"
pd.set_option("display.width", 200)

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]  # day_of_week: 0=Monday ... 6=Sunday
PRICE_TEST = 0.05  # +/-5% price scenario in the pricing section

orders = pd.read_parquet(ROOT / "data" / "orders_clean.parquet")

# ---- Zero-filled demand panel (used for all averages below) ----------------
# The export only has a row when something sold, so a 0-cup hour is missing, not zero.
panel = orders.groupby(["date", "kitchen", "sku", "hour"])["units_sold"].sum()
full_index = pd.MultiIndex.from_product(
    [pd.date_range(orders["date"].min(), orders["date"].max()), sorted(orders["kitchen"].unique()),
     sorted(orders["sku"].unique()), range(24)],
    names=["date", "kitchen", "sku", "hour"])
panel = panel.reindex(full_index, fill_value=0).reset_index()
launch = orders.groupby("sku")["date"].min().rename("launch_date")
panel = panel.join(launch, on="sku")
panel = panel[panel["date"] >= panel["launch_date"]].drop(columns="launch_date")
panel["day_of_week"] = panel["date"].dt.dayofweek
print(f"Demand panel: {len(panel):,} rows, {(panel['units_sold'] == 0).mean():.1%} are zero-sale hours\n")

panel["day_name"] = pd.Categorical(panel["day_of_week"].map(dict(enumerate(DAY_NAMES))),
                                   categories=DAY_NAMES, ordered=True)
panel["month"] = panel["date"].dt.to_period("M").dt.to_timestamp()

# ---- 1. Mixed Berry Premium launch check -------------------------------
mb_launch = orders[orders["sku"] == "MixedBerryPremium"].groupby("kitchen")["date"].min()
print("Mixed Berry Premium first sale per kitchen:\n", mb_launch.dt.date.to_string(), "\n")
print("Panel start date per SKU:\n", panel.groupby("sku")["date"].min().dt.date.to_string(), "\n")

# ---- 2. Hour x weekday heatmap (avg cups per kitchen-hour) ---------------
slot = panel.groupby(["date", "day_name", "hour", "kitchen"], observed=True)["units_sold"].sum().reset_index()
heat = slot.pivot_table(index="day_name", columns="hour", values="units_sold", aggfunc="mean", observed=True)

# Chart data for app.py (charts are drawn there, natively)
heat.round(1).stack().rename("avg_cups").reset_index().to_csv(DATA_DIR / "chart_heatmap.csv", index=False)

# ---- 3. Kitchen x hour line ----------------------------------------------
kh = (panel.groupby(["date", "kitchen", "hour"])["units_sold"].sum()
      .groupby(["kitchen", "hour"]).mean().reset_index(name="avg_cups_per_day"))
kh.pivot(index="hour", columns="kitchen", values="avg_cups_per_day").round(1).to_csv(DATA_DIR / "chart_kitchen_hour.csv")

# ---- 4. Monthly and daily cups by SKU -------------------------------------
monthly = panel.groupby(["month", "sku"])["units_sold"].sum().reset_index()
monthly.pivot(index="month", columns="sku", values="units_sold").to_csv(DATA_DIR / "chart_monthly_sku.csv")

daily = panel.groupby(["date", "sku"])["units_sold"].sum().reset_index()

# ---- 5. Demand summary tables ---------------------------------------------
all_hours = panel.groupby(["date", "hour"])["units_sold"].sum().groupby("hour").mean()
print("Top 5 peak hours (avg cups per day, all kitchens):")
print(all_hours.nlargest(5).round(1).to_string(), "\n")

print("Busiest weekday slots (avg cups per kitchen-hour):")
print(heat.stack().nlargest(5).round(1).to_string(), "\n")

print("Quietest weekday slots (avg cups per kitchen-hour):")
print(heat.stack().nsmallest(5).round(2).to_string(), "\n")

print("Kitchen totals:")
kt = orders.groupby("kitchen").agg(cups=("units_sold", "sum"), revenue_thb=("gross_revenue_thb", "sum"))
kt["share_%"] = (kt["cups"] / kt["cups"].sum() * 100).round(1)
print(kt.sort_values("cups", ascending=False).to_string(), "\n")

print("Peak hour per kitchen:")
print(kh.loc[kh.groupby("kitchen")["avg_cups_per_day"].idxmax()].set_index("kitchen").round(1).to_string(), "\n")

print("Average cups per day by SKU (from each SKU's launch):")
print(daily.groupby("sku")["units_sold"].mean().round(0).sort_values(ascending=False).to_string(), "\n")

# ---- 6. Pricing: is each item's price right? ------------------------------
sheets = pd.read_excel(PATH, sheet_name=["platform_commission_rate", "weekly_fruit_cost",
                                         "cost_assumptions", "rate_code_dim"])
commission = sheets["platform_commission_rate"].set_index("platform_code")["commission_rate"]
unit_costs = (sheets["cost_assumptions"].iloc[:5]
              .set_index("sku")[["base_price_thb", "packaging_cost_per_cup_thb", "labor_cost_per_cup_thb"]]
              .astype(float))
fruit = sheets["weekly_fruit_cost"].groupby("sku")["fruit_cost_per_cup_thb"].mean()  # avg over weeks sold
fruit_recent = (sheets["weekly_fruit_cost"].sort_values("week_start")
                .groupby("sku")["fruit_cost_per_cup_thb"].apply(lambda s: s.tail(4).mean()))

# a) Margin per cup at full price.
lm_share = orders.assign(lm=orders["platform"].eq("LM") * orders["units_sold"]).groupby("sku")[["lm", "units_sold"]].sum()
price = unit_costs.copy()
price["fruit_cost"] = fruit
price["commission_blend"] = commission["LM"] * lm_share["lm"] / lm_share["units_sold"] \
    + commission["GB"] * (1 - lm_share["lm"] / lm_share["units_sold"])
price["net_price"] = price["base_price_thb"] * (1 - price["commission_blend"])
price["var_cost"] = price["fruit_cost"] + price["packaging_cost_per_cup_thb"] + price["labor_cost_per_cup_thb"]
price["margin_per_cup"] = price["net_price"] - price["var_cost"]
price["margin_%_of_price"] = price["margin_per_cup"] / price["base_price_thb"] * 100
price["margin_per_cup_recent"] = price["margin_per_cup"] + price["fruit_cost"] - fruit_recent
# Price that gives the same margin % as the yearly average, at today's fruit cost
price["price_to_hold_margin_%"] = ((fruit_recent + price["packaging_cost_per_cup_thb"] + price["labor_cost_per_cup_thb"])
                                   / (1 - price["commission_blend"] - price["margin_%_of_price"] / 100))

# b) Elasticity from promo days vs comparable normal days (same logic as 03_promo).
day = orders.groupby(["date", "kitchen", "sku", "platform"]).agg(
    promo=("promo", "first"), units=("units_sold", "sum")).reset_index()
day["dow"], day["month"] = day["date"].dt.dayofweek, day["date"].dt.to_period("M")
keys = ["kitchen", "sku", "platform", "dow"]
normal = day[day["promo"] == "RC000"]
promo = day[day["promo"].isin(["RC101", "RC103"])].copy()
promo = (promo.join(normal.groupby(keys + ["month"])["units"].mean().rename("base_fine"), on=keys + ["month"])
              .join(normal.groupby(keys)["units"].mean().rename("base_coarse"), on=keys))
promo["base_units"] = promo["base_fine"].fillna(promo["base_coarse"])
promo["discount"] = promo["promo"].map(sheets["rate_code_dim"].set_index("base_code")["discount_pct"])

# Elasticity = % change in cups / % change in price, using logs so +/- changes are symmetric.
el = promo.groupby("sku").apply(lambda g: pd.Series({
    "promo_days": len(g),
    "uplift_%": (g["units"].sum() / g["base_units"].sum() - 1) * 100,
    "avg_discount_%": np.average(g["discount"], weights=g["base_units"]) * 100,
}), include_groups=False)
el["elasticity"] = np.log(1 + el["uplift_%"] / 100) / np.log(1 - el["avg_discount_%"] / 100)
price = price.join(el)

# c) +/-5% price test, assuming the same elasticity applies to rises as to cuts.
# Profit change = new cups x new margin vs old cups x old margin (per 100 baseline cups).
for label, step in [("+5%", PRICE_TEST), ("-5%", -PRICE_TEST)]:
    new_q = (1 + step) ** price["elasticity"]
    new_margin = price["margin_per_cup"] + step * price["net_price"]
    price[f"profit_change_{label}"] = (new_q * new_margin / price["margin_per_cup"] - 1) * 100

# Cost of repricing: cups lost at the hold-margin price (same elasticity caveat as above)
price["cups_change_at_hold_price_%"] = ((price["price_to_hold_margin_%"] / price["base_price_thb"])
                                        ** price["elasticity"] - 1) * 100

# Break-even uplift for a 10% cut: how many extra cups just to stand still
cut_margin = price["margin_per_cup"] - 0.10 * price["net_price"]
price["breakeven_uplift_10%cut_%"] = (price["margin_per_cup"] / cut_margin - 1) * 100

def verdict(r):
    if r["margin_per_cup_recent"] <= 0:
        return "Below cost at today's fruit price: raise price or cut cost"
    if r["profit_change_+5%"] > 0:
        return "Room to raise price"
    if r["profit_change_-5%"] > 0:
        return "Cheaper may pay"
    return "Price about right"

price["verdict"] = price.apply(verdict, axis=1)
price = price.round(2)
price.to_csv(ROOT / "data" / "pricing_by_sku.csv")
print("Pricing by SKU (full price, blended commission, avg fruit cost):")
print(price[["base_price_thb", "commission_blend", "var_cost", "margin_per_cup", "margin_%_of_price",
             "margin_per_cup_recent", "price_to_hold_margin_%", "cups_change_at_hold_price_%", "elasticity", "breakeven_uplift_10%cut_%", "profit_change_+5%", "profit_change_-5%", "verdict"]]
      .sort_values("margin_per_cup").to_string(), "\n")


# ---- Caveats ---------------------------------------------------------------
# - Zero-hour fix: the heatmap and hourly averages now use the zero-filled panel, so
#   quiet hours are no longer overstated. This assumes "no row" means "no sales".
# - Promo days are included in the demand charts, so some peaks are partly promo-driven.
# - One year of data = one observation of each season; treat seasonality as indicative.
# - Mixed Berry's 6 months fall in the strongest season (Mar-May), so its average
#   day looks better than a full-year average would.
# - Elasticity comes from DISCOUNTS (10-15% cuts on a few dozen days). Customers often
#   react less to price rises than to visible promos, so the +5% test is a rough guide,
#   not a forecast. Run a small real price test before changing the menu.
# - Margin uses the average fruit cost across weeks; passion fruit and berries swing a
#   lot, so their margin in an expensive week is much thinner (see 04_pnl).
# - Waste is not in the per-cup margin here; 04_pnl includes it. Mixed Berry looks
#   worse after waste.
