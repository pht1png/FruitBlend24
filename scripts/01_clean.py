"""01_clean.py - Clean FruitBlend24 orders_hourly and log every data-quality decision.

Outputs:
    data/orders_clean.parquet
    data/waste_clean.parquet
    data/cleaning_log.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd

# ---- Config -------------------------------------------------------------
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent  # repo root: workbook and data/ live here
XLSX_NAME = "FruitBlend24_Intern_Case_Data.xlsx"
# Look for the workbook next to this script, then one folder up
PATH = next((p for p in [HERE / XLSX_NAME, ROOT / XLSX_NAME] if p.exists()), None)
assert PATH is not None, f"Can't find {XLSX_NAME} in {HERE} or {ROOT}"
OUT_DIR = ROOT / "data"
OUT_DIR.mkdir(exist_ok=True)


log = []  # (issue, rows, action, reason)


def add_log(issue, rows, action, reason):
    log.append((issue, int(rows), action, reason))
    print(f"[{issue}] rows={rows:,} -> {action}")


# ---- 1. Load -------------------------------------------------------------
sheets = pd.read_excel(PATH, sheet_name=None)
df = sheets["orders_hourly"].copy()
print(f"Loaded orders_hourly: {len(df):,} rows")

# ---- 2. Exact duplicates -------------------------------------------------
n_dupes = df.duplicated().sum()
df = df.drop_duplicates().reset_index(drop=True)
add_log("exact_duplicates", n_dupes, "dropped",
        "Identical rows across all columns = double export")

# ---- 3. Map raw item names -> 5 SKUs -------------------------------------
df["item_name_raw"] = df["item_name_raw"].str.strip()

SKU_MAP = {
    # Watermelon
    "Watermelon Ice": "Watermelon", "watermelon ice": "Watermelon",
    "Watermelon Smoothie": "Watermelon", "Watermelon smoothy": "Watermelon",
    "แตงโมปั่น": "Watermelon", "แตงโมปั่นสด": "Watermelon", "แตงโมปั่น (ไซส์ M)": "Watermelon",
    # Pineapple
    "Pineapple Ice": "Pineapple", "pineapple ice": "Pineapple",
    "Pineapple Smoothie": "Pineapple", "Pineapple smoothie": "Pineapple",
    "สับปะรดปั่น": "Pineapple", "สัปปะรดปั่น": "Pineapple",
    # Guava
    "Guava Ice": "Guava", "guava ice": "Guava", "Guava Smoothie": "Guava",
    "ฝรั่งปั่น": "Guava", "ฝรั่งปั่น (ใส่เกลือ)": "Guava",
    # Passion fruit
    "Passion Fruit Ice": "PassionFruit", "passionfruit ice": "PassionFruit",
    "Passion Fruit Smoothie": "PassionFruit",
    "เสาวรสปั่น": "PassionFruit", "เสาวรสปั่นเข้มข้น": "PassionFruit",
    # Mixed Berry Premium
    "Mixed Berry Premium": "MixedBerryPremium", "Mixed Berry (Premium)": "MixedBerryPremium",
    "berry premium smoothie": "MixedBerryPremium",
    "เบอร์รี่ปั่นพรีเมียม": "MixedBerryPremium", "เบอร์รี่รวมพรีเมียม": "MixedBerryPremium",
    # Non-menu items (removed below)
    "น้ำส้มปั่น (เมนูทดลอง)": "NON_MENU",  # trial orange smoothie
    "Combo Set A (2 แก้ว)": "NON_MENU",    # combo bundle, not a single SKU
    "แก้วเปล่า": "NON_MENU",               # empty cup
}

unknown = set(df["item_name_raw"]) - set(SKU_MAP)
assert not unknown, f"Unmapped item names: {unknown}"
df["sku"] = df["item_name_raw"].map(SKU_MAP)

non_menu = df["sku"] == "NON_MENU"
add_log("non_menu_items", non_menu.sum(), "dropped",
        "Trial orange, Combo Set A, empty cup are not among the 5 menu SKUs")
df = df[~non_menu].reset_index(drop=True)
add_log("item_name_variants", df["item_name_raw"].nunique(), "mapped",
        "Raw names (TH/EN/casing/typos) mapped to 5 SKUs via explicit dict")

add_log("duplicates_after_mapping", df.duplicated(["date", "hour", "kitchen", "sku", "rate_code"]).sum(),
        "checked", "One row per hour x kitchen x SKU x rate code once names are unified")

# ---- 4. Enrich: SKU code, rate code parts, base price, discount ----------
df = df.merge(sheets["sku_code_dim"], on="sku", how="left")

parts = df["rate_code"].str.split("-", expand=True)
df["platform"] = parts[0]
df["promo"] = parts[1]
df["promo_sku"] = parts[2]  # only filled for RC101 bundle deals

base_price = sheets["cost_assumptions"].iloc[:5][["sku", "base_price_thb"]]  # overhead table sits below
df = df.merge(base_price, on="sku", how="left")

discounts = sheets["rate_code_dim"][["base_code", "discount_pct"]]
df = df.merge(discounts, left_on="promo", right_on="base_code", how="left").drop(columns="base_code")
assert df[["sku_code", "base_price_thb", "discount_pct"]].notna().all().all(), "Merge left NaNs"

# ---- 5. Consistency guards ----------------------------------------------
assert np.isclose(df["price_thb"], df["base_price_thb"] * (1 - df["discount_pct"]), atol=0.01).all(), "price != base x (1 - discount)"
assert np.isclose(df["gross_revenue_thb"], df["price_thb"] * df["units_sold"], atol=0.01).all(), "revenue != price x units"
assert ((df["promo"] != "RC101") | (df["promo_sku"] == df["sku_code"])).all(), "Bundle Deal code doesn't match the item sold"

# Every kitchen must have all 365 days.
days_per_kitchen = df.groupby("kitchen")["date"].nunique()
assert len(days_per_kitchen) == 4 and (days_per_kitchen == 365).all(), f"missing days:\n{days_per_kitchen}"

# ---- 6. Cost sheets: weekly_fruit_cost and waste_daily -----------------------
fruit = sheets["weekly_fruit_cost"].copy()
fruit["week_start"] = pd.to_datetime(fruit["week_start"])
add_log("fruit_cost_duplicates", fruit.duplicated(["week_start", "sku"]).sum(), "checked",
        "One cost per SKU per week")
add_log("fruit_cost_not_monday", (fruit["week_start"].dt.weekday != 0).sum(), "checked",
        "week_start is always a Monday")
add_log("fruit_cost_gap_mb_launch", int(df.loc[df["sku"] == "MixedBerryPremium", "date"].min().weekday() == 6),
        "backfilled in 03/04", "Mixed Berry sold Sun 1 Mar; first cost week is Mon 2 Mar")

waste = sheets["waste_daily"].copy()
waste["date"] = pd.to_datetime(waste["date"])
add_log("waste_duplicates", waste.duplicated(["date", "kitchen", "sku"]).sum(), "checked",
        "One row per kitchen x SKU x day")

# Missing waste cost: all on Mixed Berry launch day (no fruit-cost week yet).
no_cost = waste["est_waste_cost_thb"].isna()
pack = sheets["cost_assumptions"].iloc[:5].set_index("sku")["packaging_cost_per_cup_thb"].astype(float)
# Nearest fruit-cost week on or after the date (same backfill rule as 03/04)
fix = pd.merge_asof(waste[no_cost].reset_index().sort_values("date"), fruit.sort_values("week_start"),
                    left_on="date", right_on="week_start", by="sku", direction="forward").set_index("index")
waste.loc[no_cost, "est_waste_cost_thb"] = (fix["units_wasted"]
                                            * (fix["fruit_cost_per_cup_thb"] + fix["sku"].map(pack))).round(2)
add_log("waste_cost_missing", no_cost.sum(), "imputed",
        "units x (next week's fruit cost + packaging); all Mixed Berry on launch day 1 Mar")
assert waste["est_waste_cost_thb"].notna().all()

# Missing kitchen x SKU x day rows (from each SKU's first waste day)
start = waste.groupby("sku")["date"].min()
expected = sum(((waste["date"].max() - d).days + 1) * waste["kitchen"].nunique() for d in start)
add_log("waste_rows_missing", expected - len(waste), "left as 0",
        "No row = no waste recorded; too few to matter (vs 6.5k rows)")
add_log("waste_mb_launch_spike", ((waste["sku"] == "MixedBerryPremium") & (waste["units_wasted"] > 30)).sum(),
        "kept", "Mixed Berry >30 cups/day wasted in first weeks = launch over-prep, real cost")

# ---- 7. Save -------------------------------------------------------------
df.to_parquet(OUT_DIR / "orders_clean.parquet", index=False)
waste.to_parquet(OUT_DIR / "waste_clean.parquet", index=False)
log_df = pd.DataFrame(log, columns=["issue", "rows", "action", "reason"])
log_df.to_csv(OUT_DIR / "cleaning_log.csv", index=False, encoding="utf-8-sig")

print(f"\nClean rows: {len(df):,}")
print(log_df.to_string(index=False))

# ---- Caveats ---------------------------------------------------------------
# - Hours with zero sales have NO row (rows exist only when something sold). Any
#   hourly average must account for this, or it will overstate quiet hours.
# - "Exact duplicate" assumes two identical rows can't both be real. That's very
#   likely here, but it is an assumption: say so in the deck.
# - Price checks only prove internal consistency with the rate code, not that the
#   platform actually charged that price.
