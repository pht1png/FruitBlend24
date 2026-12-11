import pandas as pd
import streamlit as st

from app_data import MONEY, load, nice, series_chart, thb

# One row per promo, both platforms. '%' renamed so itertuples() keeps the column names.
promo = load("promo_overview").rename(columns=lambda c: c.replace("_%", "_pct"))
by_platform = load("promo_summary")
by_sku = load("promo_by_sku").assign(sku=lambda d: d["sku"].map(nice),
                                     promo=lambda d: d["promo"].map(promo.set_index("promo")["name"]))
lost = 1 - promo["promo_margin_per_cup"] / promo["base_margin_per_cup"]
worst = promo.loc[promo["incremental_profit_thb"].idxmin()]

c1, c2 = st.columns(2)
c1.metric("Promo cost vs normal days, full year", thb(promo["incremental_profit_thb"].sum()), border=True)
c2.metric("Promos that pay for themselves", f"{(promo['incremental_profit_thb'] > 0).sum()} of {len(promo)}",
          border=True)

# ---- The promos ------------------------------------------------------------------
st.subheader("The three promos", anchor=False)
for col, r in zip(st.columns(len(promo)), promo.itertuples()):
    with col.container(border=True, height="stretch"):
        st.markdown(f"**{r.name}** `{r.promo}`")
        st.markdown(f"**{r.discount_pct:.0f}% off** for a whole day, {r.days} days a year")
        ran = r.months.split(", ")
        gone = [m for m in pd.date_range("2026-01", periods=12, freq="MS").strftime("%b") if m not in ran]
        months = f"{ran[0]}-{ran[-1]}" if len(gone) > 6 else "every month" + (f" except {', '.join(gone)}" if gone else "")
        items = f"{r.items_per_day:.0f} item" + ("s" if r.items_per_day >= 1.5 else "")
        st.caption(f"Usually {items} at a time, in all {r.kitchens_per_day:.0f} kitchens. Runs {months}.")

# ---- 1. Margin ---------------------------------------------------------------------
st.subheader("1. What does a promo give away?", anchor=False)
losers = by_sku[by_sku["promo_margin_per_cup"] < 0]
st.markdown(
    f"**{lost.min():.0%}-{lost.max():.0%} of the profit on every cup.** After the discount, commission and costs, a "
    f"promo cup keeps ฿{promo['promo_margin_per_cup'].min():.1f}-{promo['promo_margin_per_cup'].max():.1f}, against "
    f"฿{promo['base_margin_per_cup'].min():.1f}-{promo['base_margin_per_cup'].max():.1f} on a normal day. The "
    "discount comes straight off the profit, because the costs stay the same."
    + ("" if losers.empty else " **Exception: " + " and ".join(
        f"{r.sku} under {r.promo} loses ฿{-r.promo_margin_per_cup:.1f} on every cup" for r in losers.itertuples())
       + ".**"))

left, right = st.columns(2)
with left, st.container(border=True, height="stretch"):
    st.markdown(f"**A promo cup keeps only {1 - lost.max():.0%}-{1 - lost.min():.0%} of a normal cup's profit**")
    st.caption("Profit per cup after commission & all variable costs. 'Normal day' prices the same items, kitchens, "
               "platforms & dates as each promo at full price, so it differs a little from promo to promo.")
    series_chart(promo[["name", "base_margin_per_cup", "promo_margin_per_cup"]]
                 .rename(columns={"base_margin_per_cup": "Normal day", "promo_margin_per_cup": "Promo day"}),
                 "name", "bar", fmt="฿%.1f", alt="Profit per cup, normal day vs promo day, for each promo")
with right, st.container(border=True, height="stretch"):
    st.markdown("**Mixed Berry loses money on promo cups**")
    st.caption("Profit per promo cup, by item. Below zero = each cup sold loses money.")
    series_chart(by_sku.pivot(index="sku", columns="promo", values="promo_margin_per_cup").reset_index(), "sku",
                 "bar", fmt="฿%.1f", alt="Profit per promo cup by item: Mixed Berry is below zero under two promos")

# ---- 2. Demand ---------------------------------------------------------------------
st.subheader("2. How many extra cups does that take, and did it get them?", anchor=False)
st.markdown(
    "If each cup earns half as much, a promo has to sell about twice the cups just to break even. **Every promo "
    "sells more, but none sells enough.**\n"
    + "\n".join(f"- **{r.name}:** for every 100 cups on a normal day it sold **{100 + r.uplift_pct:.0f}** "
                f"(+{r.uplift_pct:.0f}%) but needed **{100 + r.breakeven_uplift_pct:.0f}** "
                f"(+{r.breakeven_uplift_pct:.0f}%)." for r in promo.itertuples()))

left, right = st.columns(2)
with left, st.container(border=True, height="stretch"):
    st.markdown("**Every promo falls short of the cups it needs**")
    st.caption("Cups per 100 normal-day cups. 'Needed' is where the promo would earn the same profit as a normal day.")
    series_chart(pd.DataFrame({"promo": promo["name"], "Normal day": 100,
                               "Sold on promo day": 100 + promo["uplift_pct"],
                               "Needed to break even": 100 + promo["breakeven_uplift_pct"]}),
                 "promo", "bar", fmt="%.0f cups",
                 alt="Per 100 normal-day cups, each promo sold fewer cups than it needed to break even")
with right, st.container(border=True, height="stretch"):
    st.markdown("**Seasonal Push barely moves demand on any item**")
    st.caption("Extra cups sold vs a normal day, by item.")
    series_chart(by_sku.pivot(index="sku", columns="promo", values="uplift_%").reset_index(), "sku", "bar",
                 fmt="%.0f%%", alt="Extra cups by item: Double Day lifts every item the most and Seasonal Push the least")

# ---- 3. Result ---------------------------------------------------------------------
st.subheader("3. So what's the result?", anchor=False)
st.markdown(f"**Every promo earns less than a normal day would have. Together they cost "
            f"{thb(-promo['incremental_profit_thb'].sum())} a year.** {worst['name']} loses the most "
            f"({thb(-worst['incremental_profit_thb'])}). It gives away "
            f"{1 - worst['promo_margin_per_cup'] / worst['base_margin_per_cup']:.0%} of each cup's profit and sells "
            f"only {worst['uplift_pct']:.0f}% more cups.")
with st.container(border=True):
    st.markdown("**Extra profit vs comparable normal days, full year**")
    chart = promo.sort_values("incremental_profit_thb", ascending=False)[["name", "incremental_profit_thb"]]
    st.echarts_chart(
        {
            "tooltip": {"trigger": "axis", "valueFormatter": "฿%,d"},
            "dataset": {"source": chart},
            "xAxis": {"type": "value", "axisLabel": {"formatter": "compact"}},
            "yAxis": {"type": "category"},
            "series": [{"type": "bar", "name": "Extra profit", "encode": {"x": "incremental_profit_thb", "y": "name"},
                        "label": {"show": True, "position": "left", "formatter": "compact"}}],
        },
        height=60 + 40 * len(chart),
        alt="Extra profit per promo for the year: all three are negative",
    )

with st.expander("Detail by platform", icon=":material/table:"):
    st.dataframe(
        by_platform[["platform", "promo", "name", "promo_days", "uplift_%", "breakeven_uplift_%",
                     "base_margin_per_cup", "promo_margin_per_cup", "incremental_profit_thb"]]
        .assign(platform=lambda d: d["platform"].map({"LM": "LINE MAN", "GB": "Grab"})),
        hide_index=True,
        column_config={
            "platform": "Platform",
            "promo": "Code",
            "name": "Name",
            "promo_days": st.column_config.NumberColumn("Days", format="%d"),
            "uplift_%": st.column_config.NumberColumn("Extra cups", format="%.0f%%"),
            "breakeven_uplift_%": st.column_config.NumberColumn("Extra cups needed", format="%.0f%%"),
            "base_margin_per_cup": st.column_config.NumberColumn("Profit/cup, normal", format="฿%.1f"),
            "promo_margin_per_cup": st.column_config.NumberColumn("Profit/cup, promo", format="฿%.1f"),
            "incremental_profit_thb": st.column_config.NumberColumn("Extra profit", format=MONEY),
        },
        alt="Promo results per platform and code: uplift, profit per cup, profit impact",
    )
