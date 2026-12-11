"""03_promo.py - Are the promo/rate codes worth running?

For every platform x promo, compare promo-day sales with comparable normal days,
then check whether the extra cups make up for the lower margin per cup.

Reads data/orders_clean.parquet (run 01_clean.py first) and the workbook.
Outputs: data/promo_summary.csv (per platform), promo_overview.csv (per promo), promo_by_sku.csv
"""
from pathlib import Path

import pandas as pd

# ---- Config -------------------------------------------------------------
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
XLSX_NAME = "FruitBlend24_Intern_Case_Data.xlsx"
PATH = next((p for p in [HERE / XLSX_NAME, ROOT / XLSX_NAME] if p.exists()), None)
assert PATH is not None, f"Can't find {XLSX_NAME} in {HERE} or {ROOT}"

df = pd.read_parquet(ROOT / "data" / "orders_clean.parquet")
sheets = pd.read_excel(PATH, sheet_name=["platform_commission_rate", "weekly_fruit_cost",
                                         "cost_assumptions", "rate_code_dim"])

# ---- 1. Per-cup costs ----------------------------------------------------
# Commission: read from the sheet, not hard-coded (LM 30%, GB 24% at time of writing)
commission = sheets["platform_commission_rate"].set_index("platform_code")["commission_rate"]
print("Commission rates:\n", commission.to_string(), "\n")
df["commission_rate"] = df["platform"].map(commission)

# Packaging + labor: first 5 rows of cost_assumptions (overhead table sits below)
unit_costs = sheets["cost_assumptions"].iloc[:5][["sku", "packaging_cost_per_cup_thb", "labor_cost_per_cup_thb"]]
unit_costs = unit_costs.astype({"packaging_cost_per_cup_thb": float, "labor_cost_per_cup_thb": float})
df = df.merge(unit_costs, on="sku", how="left")

# Fruit cost changes weekly.
fruit = sheets["weekly_fruit_cost"].copy()
fruit["week_start"] = pd.to_datetime(fruit["week_start"])
df["week_start"] = df["date"] - pd.to_timedelta(df["date"].dt.weekday, unit="D")  # Monday of that week
df = df.merge(fruit, on=["week_start", "sku"], how="left")
# Mixed Berry sold on Sun 1 Mar 2026, but its first cost row is the week of 2 Mar.
df["fruit_cost_per_cup_thb"] = df.groupby("sku")["fruit_cost_per_cup_thb"].transform(lambda s: s.bfill())
assert df["fruit_cost_per_cup_thb"].notna().all()

# Contribution per cup = what we keep after platform + all variable costs
df["net_price"] = df["price_thb"] * (1 - df["commission_rate"])
df["var_cost"] = df["fruit_cost_per_cup_thb"] + df["packaging_cost_per_cup_thb"] + df["labor_cost_per_cup_thb"]
df["contribution"] = df["units_sold"] * (df["net_price"] - df["var_cost"])

# ---- 2. Daily totals -----------------------------------------------------
keys = ["date", "kitchen", "sku", "platform"]
daily = df.groupby(keys).agg(
    promo=("promo", "first"),  # one promo per kitchen/sku/platform/day (verified in exploration)
    units=("units_sold", "sum"),
    contribution=("contribution", "sum"),
    base_price=("base_price_thb", "first"),
    commission_rate=("commission_rate", "first"),
    var_cost=("var_cost", "mean"),
    n_promos=("promo", "nunique"),
).reset_index()
assert (daily["n_promos"] == 1).all(), "Some day mixes promos; 'first' would mislabel it"
daily["dow"] = daily["date"].dt.dayofweek
daily["month"] = daily["date"].dt.to_period("M")

# ---- 3. Baseline: comparable normal days ---------------------------------
normal = daily[daily["promo"] == "RC000"]
base_cols = ["kitchen", "sku", "platform", "dow"]
fine = normal.groupby(base_cols + ["month"])["units"].mean().rename("base_units_fine")
coarse = normal.groupby(base_cols)["units"].mean().rename("base_units_coarse")

promo_days = daily[daily["promo"] != "RC000"].copy()
promo_days = promo_days.join(fine, on=base_cols + ["month"]).join(coarse, on=base_cols)
# Fallback to the all-year weekday average if that month has no normal day to compare
promo_days["base_units"] = promo_days["base_units_fine"].fillna(promo_days["base_units_coarse"])

# What those baseline cups would have earned at full price
promo_days["base_margin_per_cup"] = (promo_days["base_price"] * (1 - promo_days["commission_rate"])
                                     - promo_days["var_cost"])
promo_days["base_contribution"] = promo_days["base_units"] * promo_days["base_margin_per_cup"]

# ---- 4. Summary per platform x promo -------------------------------------
summary = promo_days.groupby(["platform", "promo"]).agg(
    promo_days=("date", "nunique"),
    units=("units", "sum"),
    base_units=("base_units", "sum"),
    contribution=("contribution", "sum"),
    base_contribution=("base_contribution", "sum"),
)
summary["base_margin_per_cup"] = summary["base_contribution"] / summary["base_units"]
summary["promo_margin_per_cup"] = summary["contribution"] / summary["units"]
summary["uplift_%"] = (summary["units"] / summary["base_units"] - 1) * 100
# Break-even uplift: how many extra cups the promo needs just to earn the same as a normal day
summary["breakeven_uplift_%"] = (summary["base_margin_per_cup"] / summary["promo_margin_per_cup"] - 1) * 100
summary["incremental_profit_thb"] = summary["contribution"] - summary["base_contribution"]
summary["verdict"] = summary["incremental_profit_thb"].map(lambda x: "PAYS OFF" if x > 0 else "LOSES MONEY")
# RC102 is meant to buy NEW customers, so a same-day loss can be fine if they come back.
# Repeat cups at full margin needed per extra promo cup to win the loss back:
summary["repeat_cups_to_payback"] = (-summary["incremental_profit_thb"].clip(upper=0)
                                     / summary["base_margin_per_cup"] / (summary["units"] - summary["base_units"]))


def recommend(r):
    if r["incremental_profit_thb"] > 0:
        return "Keep"
    if r["promo"] == "RC102":
        # shortcut: no customer IDs in the data, so this is per extra cup, not per new user; switch to repeat rate per new user once the platforms share customer IDs
        return (f"Keep only if every extra promo cup brings back >= {r['repeat_cups_to_payback']:.1f} "
                "full-price cups later; track new-user repeat rate")
    if r["uplift_%"] < r["breakeven_uplift_%"] / 2:
        return "Stop: uplift under half of break-even"
    return "Reduce discount or target best SKUs"


names = sheets["rate_code_dim"].set_index("base_code")["rate_code_name"]
summary = summary.reset_index()
summary["recommendation"] = summary.apply(recommend, axis=1)
summary.insert(2, "name", summary["promo"].map(names))
summary = summary.round(1).sort_values("incremental_profit_thb")

pd.set_option("display.width", 200)
print("Promo performance vs comparable normal days:")
print(summary[["platform", "promo", "name", "promo_days", "uplift_%", "breakeven_uplift_%",
               "base_margin_per_cup", "promo_margin_per_cup", "incremental_profit_thb", "verdict"]]
      .to_string(index=False), "\n")
print("Recommendations:")
print(summary[["platform", "promo", "name", "recommendation"]].to_string(index=False), "\n")
print(f"Total promo cost vs normal days: {summary['incremental_profit_thb'].sum():,.0f} THB/year\n")
summary.to_csv(ROOT / "data" / "promo_summary.csv", index=False)

# Per promo x item (both platforms): did it lift demand, and is any margin left per cup?
by_sku = promo_days.groupby(["promo", "sku"])[["units", "base_units", "contribution", "base_contribution"]].sum()
by_sku["uplift_%"] = (by_sku["units"] / by_sku["base_units"] - 1) * 100
by_sku["base_margin_per_cup"] = by_sku["base_contribution"] / by_sku["base_units"]
by_sku["promo_margin_per_cup"] = by_sku["contribution"] / by_sku["units"]
by_sku = by_sku.reset_index().round(1)
print("By promo x item: uplift and margin per cup (promo day vs normal day):")
print(by_sku[["promo", "sku", "uplift_%", "base_margin_per_cup", "promo_margin_per_cup"]].to_string(index=False), "\n")
by_sku.to_csv(ROOT / "data" / "promo_by_sku.csv", index=False)

# Per promo (both platforms): what each promo is, and its result.
by_promo = promo_days.groupby("promo").agg(
    days=("date", "nunique"), units=("units", "sum"), base_units=("base_units", "sum"),
    contribution=("contribution", "sum"), base_contribution=("base_contribution", "sum"))
by_promo["discount_%"] = df[df["promo"] != "RC000"].groupby("promo")["discount_pct"].median() * 100
per_day = promo_days.groupby(["promo", "date"]).agg(items=("sku", "nunique"), kitchens=("kitchen", "nunique"))
by_promo["items_per_day"] = per_day.groupby("promo")["items"].median()
by_promo["kitchens_per_day"] = per_day.groupby("promo")["kitchens"].median()
by_promo["months"] = promo_days.groupby("promo")["date"].agg(
    lambda d: ", ".join(pd.Series(sorted(d.dt.month.unique())).map(lambda m: pd.Timestamp(2026, m, 1).strftime("%b"))))
by_promo["base_margin_per_cup"] = by_promo["base_contribution"] / by_promo["base_units"]
by_promo["promo_margin_per_cup"] = by_promo["contribution"] / by_promo["units"]
by_promo["uplift_%"] = (by_promo["units"] / by_promo["base_units"] - 1) * 100
by_promo["breakeven_uplift_%"] = (by_promo["base_margin_per_cup"] / by_promo["promo_margin_per_cup"] - 1) * 100
by_promo["incremental_profit_thb"] = by_promo["contribution"] - by_promo["base_contribution"]
by_promo["repeat_cups_to_payback"] = (-by_promo["incremental_profit_thb"].clip(upper=0)
                                      / by_promo["base_margin_per_cup"] / (by_promo["units"] - by_promo["base_units"]))
by_promo = by_promo.reset_index()
by_promo["recommendation"] = by_promo.apply(recommend, axis=1)
by_promo.insert(1, "name", by_promo["promo"].map(names))
assert abs(by_promo["incremental_profit_thb"].sum() - summary["incremental_profit_thb"].sum()) < 1, "promo totals differ"
by_promo = by_promo.round(1)
print("By promo (both platforms):")
print(by_promo.drop(columns=["contribution", "base_contribution"]).to_string(index=False), "\n")
by_promo.to_csv(ROOT / "data" / "promo_overview.csv", index=False)

# RC101 is single-SKU, so it's worth checking which SKUs it works for
rc101 = promo_days[promo_days["promo"] == "RC101"].groupby(["platform", "sku"]).agg(
    days=("date", "nunique"), units=("units", "sum"), base_units=("base_units", "sum"),
    incremental_profit_thb=("contribution", "sum"))
rc101["incremental_profit_thb"] -= promo_days[promo_days["promo"] == "RC101"].groupby(
    ["platform", "sku"])["base_contribution"].sum()
rc101["uplift_%"] = (rc101["units"] / rc101["base_units"] - 1) * 100
print("RC101 Bundle Deal by SKU:")
print(rc101.round(1).to_string(), "\n")
