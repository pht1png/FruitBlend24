# FruitBlend24: revenue and inventory review

Analysis of 12 months of FruitBlend24 orders (Sep 2025 to Aug 2026), presented as a Streamlit app.

## How to run

```bash
python -m venv venv && venv\Scripts\activate      # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python scripts/01_clean.py      # then 02_demand, 03_promo, 04_pnl, 05_inventory, in order
streamlit run app.py
```

Each script writes its results to `data/`, and the app only reads those files. Re-running the scripts updates every number in the app.

| Task                   | Script                    | App page            |
| ---------------------- | ------------------------- | ------------------- |
| 1. Data quality        | `scripts/01_clean.py`     | Data quality        |
| 2. Demand & pricing    | `scripts/02_demand.py`    | Demand & pricing    |
| 3. Promotions          | `scripts/03_promo.py`     | Promotions          |
| 4. P&L vs budget       | `scripts/04_pnl.py`       | P&L vs budget       |
| 5. Inventory & outlook | `scripts/05_inventory.py` | Inventory & outlook |
| 6. Findings            | `app.py`, `pages/`        | Summary             |

## Tools

Python (pandas, numpy, pyarrow) for the analysis, and Streamlit with ECharts for the app.
