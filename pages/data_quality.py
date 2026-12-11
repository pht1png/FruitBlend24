import streamlit as st

from app_data import load

log = load("cleaning_log")
n = log.set_index("issue")["rows"]  # rows affected per check, written by scripts/01_clean.py

c1, c2 = st.columns(2)
c1.metric("Rows dropped", f"{n['exact_duplicates'] + n['non_menu_items']:,}", border=True,
          help="Exact duplicates and non-menu items.")
c2.metric("Item name spellings unified", n["item_name_variants"], border=True,
          help="Thai/English, casing and typos mapped to the 5 menu items.")

st.subheader("How I cleaned the data, step by step", anchor=False)


def step(title: str, icon: str, problem: str, action: str, why: str):
    with st.container(border=True):
        st.subheader(f"{icon} {title}", anchor=False)
        st.markdown(f"##### What we found\n{problem}")
        st.markdown(f"##### What we did\n{action}")
        st.info(f"**Why it matters:** {why}")


step("1. Remove duplicate rows", ":material/delete:",
     f"{n['exact_duplicates']:,} rows that are identical in every column: same hour, kitchen, item, price and units.",
     "Dropped them with pandas' drop_duplicates.",
     "One kitchen can't record the exact same sale twice in the same hour, and the brief warns that orders_hourly "
     "is a raw platform export.")

step("2. Map raw item names to the 5 menu items", ":material/edit:",
     f"The same drink appeared under {n['item_name_variants']} different names: Thai and English, different "
     "casing, typos.",
     "Mapped every spelling to one of the 5 menu items or a non-menu item, then checked for duplicates again, "
     "since two spellings of the same sale become identical once unified.",
     "The brief asks about the 5 menu items. The trial product, combo and empty cup are handled in the next step.")

step("3. Remove items that aren't on the menu", ":material/no_food:",
     f"{n['non_menu_items']:,} rows were a trial orange smoothie, a 2-cup combo set and an empty cup.",
     "Dropped them.",
     "The brief is about the 5 menu items, and these have no cost data, so keeping them would distort margins. ")

step("4. Fix the gaps in the waste sheet", ":material/cleaning_services:",
     f"- {n['waste_cost_missing']} waste rows had a blank cost, all Mixed Berry on its launch day, 1 Mar 2026 "
     "(one per kitchen).\n"
     f"- {n['waste_rows_missing']} days were missing from the waste sheet for one kitchen & item, for example "
     "BKK Sukhumvit Guava jumps from 11 to 13 Sep 2025.",
     "- Filled in the blank costs as cups wasted x (fruit + packaging), the same way the sheet works out the "
     "other rows.\n"
     "- Counted the missing days as zero waste.",
     "The P&L uses the waste sheet as much as the orders. A blank cost would have made those wasted cups free.")
