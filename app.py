"""app.py - FruitBlend24 findings (Task 6). Run from the project root: streamlit run /app.py

Entry point only: navigation + sidebar. Pages live in pages/, shared loaders and the
chart helper in app_data.py. All numbers come from data/*.csv written by 01-05.
"""
import streamlit as st

st.set_page_config(page_icon=":material/local_drink:", layout="wide")

page = st.navigation(
    [
        st.Page("pages/summary.py", title="Summary", icon=":material/dashboard:", default=True,
                help="Headline numbers, the 5 key insights and the recommendations, ranked by estimated impact."),
        st.Page("pages/data_quality.py", title="Data quality", icon=":material/cleaning_services:",
                help="Every issue found in the raw export and cost sheets, and what was done about it."),
        st.Page("pages/demand_pricing.py", title="Demand & pricing", icon=":material/sell:",
                help="When demand happens, by hour, kitchen and month, and whether each item's price is right."),
        st.Page("pages/promotions.py", title="Promotions", icon=":material/local_offer:",
                help="Whether each promo code pays for itself versus comparable normal days."),
        st.Page("pages/pnl_budget.py", title="P&L vs budget", icon=":material/account_balance:",
                help="The P&L built from raw data, compared with the monthly budget, by item, kitchen and platform."),
        st.Page("pages/inventory_outlook.py", title="Inventory & outlook", icon=":material/inventory_2:",
                help="The ordering approach, the Sep-Nov 2026 profit outlook and the inventory plan per kitchen."),
    ]
)

st.title(page.title, icon=page.icon, anchor=False)
page.run()

with st.sidebar:
    st.caption("FruitBlend24 Sep 2025 to Aug 2026")
