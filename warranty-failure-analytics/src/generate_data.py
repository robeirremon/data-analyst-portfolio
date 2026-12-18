"""Generate a SYNTHETIC (fictional) after-sales warranty dataset for a home-appliance maker.

Nothing here comes from a real company. The data is random but shaped like real after-sales
data: messy text, mixed date formats, money stored as text, duplicate rows and one hidden
quality problem (a bad production batch) that the analysis pipeline is expected to find.

Usage:
    python src/generate_data.py --out data --seed 42
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

# model -> (display name, avg units sold per month, base claim probability per unit)
MODELS = {
    "FAN-18-STAND": ("18in stand fan", 2200, 0.020),
    "FAN-16-DESK": ("16in desk fan", 1800, 0.018),
    "MIX-HAND-300": ("Hand mixer 300W", 1500, 0.025),
    "KET-17-STEEL": ("Steel kettle 1.7L", 1700, 0.022),
    "BLN-1000": ("Blender 1000W", 1200, 0.030),
    "HTR-OIL-9": ("Oil heater 9 fins", 700, 0.028),
}

# component -> relative failure weight per model family
COMPONENTS = ["Motor", "Capacitor", "Switch", "Power cord", "Housing", "Heating element", "Blade/Fan"]
MODEL_COMPONENT_WEIGHTS = {
    "FAN-18-STAND": [0.30, 0.15, 0.20, 0.10, 0.05, 0.00, 0.20],
    "FAN-16-DESK": [0.28, 0.16, 0.22, 0.10, 0.04, 0.00, 0.20],
    "MIX-HAND-300": [0.35, 0.05, 0.25, 0.15, 0.05, 0.00, 0.15],
    "KET-17-STEEL": [0.00, 0.00, 0.25, 0.20, 0.10, 0.45, 0.00],
    "BLN-1000": [0.40, 0.05, 0.20, 0.10, 0.10, 0.00, 0.15],
    "HTR-OIL-9": [0.00, 0.00, 0.25, 0.20, 0.10, 0.45, 0.00],
}
COMPONENT_COST_MEDIAN = {
    "Motor": 650, "Capacitor": 120, "Switch": 90, "Power cord": 70,
    "Housing": 210, "Heating element": 300, "Blade/Fan": 150,
}
REGIONS = ["Cairo", "Giza", "Alexandria", "Delta", "Upper Egypt", "Canal"]
REGION_WEIGHTS = [0.30, 0.18, 0.15, 0.17, 0.13, 0.07]

START = pd.Timestamp("2024-01-01")
MONTHS = 24
CUTOFF = pd.Timestamp("2025-12-31")

# The hidden problem: capacitors in FAN-16-DESK units sold in these months fail far more often.
BAD_MODEL = "FAN-16-DESK"
BAD_MONTHS = {pd.Timestamp("2024-09-01"), pd.Timestamp("2024-10-01")}
BAD_MULTIPLIER = 4.0


def build_sales(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for model, (_, avg_units, _) in MODELS.items():
        for m in range(MONTHS):
            month = START + pd.DateOffset(months=m)
            seasonal = 1 + 0.25 * np.sin((month.month - 4) / 12 * 2 * np.pi)
            units = max(50, int(rng.normal(avg_units * seasonal, avg_units * 0.08)))
            rows.append({"model": model, "sale_month": month, "units_sold": units})
    return pd.DataFrame(rows)


def build_claims(sales: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    claim_no = 100000
    for _, s in sales.iterrows():
        base_p = MODELS[s.model][2]
        weights = np.array(MODEL_COMPONENT_WEIGHTS[s.model], dtype=float)
        weights = weights / weights.sum()
        is_bad = s.model == BAD_MODEL and s.sale_month in BAD_MONTHS
        n_claims = rng.poisson(s.units_sold * base_p * 1.4)
        # extra capacitor failures in the bad batch
        extra_cap = rng.poisson(s.units_sold * base_p * BAD_MULTIPLIER) if is_bad else 0
        comps = list(rng.choice(COMPONENTS, size=n_claims, p=weights)) + ["Capacitor"] * extra_cap
        for comp in comps:
            sale_date = s.sale_month + pd.Timedelta(days=int(rng.integers(0, 28)))
            ttf = int(rng.weibull(1.3) * (90 if (is_bad and comp == "Capacitor") else 300))
            fail_date = sale_date + pd.Timedelta(days=max(1, ttf))
            if fail_date > CUTOFF:
                continue
            cost = float(np.round(rng.lognormal(np.log(COMPONENT_COST_MEDIAN[comp]), 0.35), 2))
            claim_no += 1
            rows.append({
                "claim_id": f"C{claim_no}",
                "model": s.model,
                "component": comp,
                "sale_date": sale_date,
                "failure_date": fail_date,
                "region": rng.choice(REGIONS, p=REGION_WEIGHTS),
                "repair_cost_egp": cost,
                "status": rng.choice(["Closed", "Open", "Rejected"], p=[0.82, 0.10, 0.08]),
            })
    return pd.DataFrame(rows)


def _fmt_date(ts: pd.Timestamp, style: int) -> str:
    if style == 0:
        return ts.strftime("%Y-%m-%d")
    if style == 1:
        return ts.strftime("%d/%m/%Y")
    return ts.strftime("%d %b %Y")


def make_messy(claims: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Turn clean claims into the kind of export a real system produces."""
    df = claims.copy()
    n = len(df)

    def vary_text(series, variants):
        out = []
        for v in series:
            choice = rng.random()
            if choice < 0.80:
                out.append(v)
            else:
                out.append(variants(v, rng))
        return out

    def text_variant(v, r):
        k = r.integers(0, 4)
        if k == 0:
            return v.lower()
        if k == 1:
            return v.upper()
        if k == 2:
            return f" {v} "
        return v.replace("-", " ")

    df["model"] = vary_text(df["model"], text_variant)
    df["component"] = vary_text(df["component"], text_variant)
    df["region"] = vary_text(df["region"], text_variant)
    df["status"] = vary_text(df["status"], text_variant)

    for col in ["sale_date", "failure_date"]:
        styles = rng.choice([0, 1, 2], size=n, p=[0.6, 0.3, 0.1])
        df[col] = [_fmt_date(ts, st) for ts, st in zip(df[col], styles)]

    costs = []
    for v in df["repair_cost_egp"]:
        r = rng.random()
        if r < 0.55:
            costs.append(f"{v:.2f}")
        elif r < 0.80:
            costs.append(f"EGP {v:,.2f}")
        elif r < 0.90:
            costs.append(f"{v:,.0f} LE")
        elif r < 0.96:
            costs.append("")
        elif r < 0.98:
            costs.append("N/A")
        else:
            costs.append("-1")
    df["repair_cost_egp"] = costs

    dupes = df.sample(frac=0.02, random_state=int(rng.integers(0, 10_000)))
    df = pd.concat([df, dupes], ignore_index=True).sample(frac=1, random_state=7).reset_index(drop=True)
    return df


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="data")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    sales = build_sales(rng)
    claims = build_claims(sales, rng)
    raw = make_messy(claims, rng)

    sales_out = sales.copy()
    sales_out["sale_month"] = sales_out["sale_month"].dt.strftime("%Y-%m-%d")
    sales_out.to_csv(out / "sales_monthly.csv", index=False)
    raw.to_csv(out / "warranty_claims_raw.csv", index=False)
    print(f"sales rows: {len(sales_out)}  raw claim rows: {len(raw)}")


if __name__ == "__main__":
    main()
