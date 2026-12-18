"""Generate SYNTHETIC (fictional) sales orders for the Excel KPI report demo.

    python src/generate_sales_data.py --out data/sales_orders.csv --seed 7
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

PRODUCTS = {  # product -> (category, unit price, unit cost)
    "Stand fan 18in": ("Cooling", 1450, 980),
    "Desk fan 16in": ("Cooling", 980, 640),
    "Air cooler 25L": ("Cooling", 4200, 3100),
    "Hand mixer": ("Kitchen", 760, 480),
    "Blender 1000W": ("Kitchen", 1350, 900),
    "Steel kettle 1.7L": ("Kitchen", 690, 430),
    "Oil heater": ("Heating", 2300, 1650),
    "Fan heater": ("Heating", 1100, 720),
}
REGIONS = ["Cairo", "Alexandria", "Delta", "Upper Egypt"]
REPS = ["Mona", "Karim", "Salma", "Omar", "Nour", "Youssef"]
YEAR = 2025


def generate(seed: int = 7, orders: int = 1500) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    month_weights = np.array([6, 6, 7, 8, 10, 12, 12, 11, 8, 7, 6, 7], dtype=float)
    month_weights /= month_weights.sum()
    rows = []
    for i in range(orders):
        month = int(rng.choice(range(1, 13), p=month_weights))
        day = int(rng.integers(1, 29))
        product = str(rng.choice(list(PRODUCTS)))
        category, price, cost = PRODUCTS[product]
        # seasonality: cooling sells in summer, heating in winter
        if category == "Cooling" and month not in (5, 6, 7, 8, 9) and rng.random() < 0.6:
            continue
        if category == "Heating" and month in (5, 6, 7, 8, 9) and rng.random() < 0.8:
            continue
        units = int(rng.integers(5, 80))
        rows.append({
            "order_id": f"SO-{YEAR}-{i + 1:05d}",
            "order_date": pd.Timestamp(YEAR, month, day),
            "region": str(rng.choice(REGIONS, p=[0.38, 0.22, 0.24, 0.16])),
            "product": product,
            "category": category,
            "sales_rep": str(rng.choice(REPS)),
            "units": units,
            "unit_price": price,
            "discount_pct": float(rng.choice([0, 0.02, 0.05, 0.08, 0.10], p=[0.35, 0.2, 0.2, 0.15, 0.1])),
            "unit_cost": cost,
        })
    return pd.DataFrame(rows).sort_values("order_date").reset_index(drop=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="data/sales_orders.csv")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    df = generate(args.seed)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    print(f"{len(df)} orders written to {args.out}")


if __name__ == "__main__":
    main()
