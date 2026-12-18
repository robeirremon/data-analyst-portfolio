"""Cleaning + analysis pipeline for the (synthetic) warranty claims dataset.

Steps
1. clean_claims   - standardise text, parse mixed date formats, parse money stored as text,
                    drop exact duplicates, drop impossible rows, and log everything that changed.
2. cohort_rates   - failures within 180 days of sale per 1,000 units sold, by model x sale month.
3. flag_cohorts   - robust (median/MAD) outlier detection inside each model.
4. pareto         - which components cause most claims, and how much they cost.
5. star_schema    - Power BI-ready tables (dimensions + facts).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

WINDOW_DAYS = 180
ROBUST_Z_THRESHOLD = 3.5
POISSON_P_THRESHOLD = 0.001  # a flagged cohort must also be statistically unlikely, not just high
MIN_COHORT_END = pd.Timestamp("2025-06-30")  # cohorts must have a full 180-day window before the cutoff


# --------------------------------------------------------------------------- cleaning
@dataclass
class CleaningLog:
    rows_in: int = 0
    exact_duplicates_removed: int = 0
    unparseable_dates: int = 0
    failure_before_sale: int = 0
    costs_missing_or_invalid: int = 0
    text_values_standardised: int = 0
    rows_out: int = 0
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "notes"} | {"notes": self.notes}


_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DMY = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
_DMON = re.compile(r"^\d{1,2} [A-Za-z]{3} \d{4}$")


def parse_mixed_dates(series: pd.Series) -> pd.Series:
    """Parse ISO (2025-03-04), day-first (04/03/2025) and '04 Mar 2025' strings.

    Each pattern is parsed with an explicit format so day/month are never guessed.
    """
    s = series.astype("string").str.strip()
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    for pattern, fmt in ((_ISO, "%Y-%m-%d"), (_DMY, "%d/%m/%Y"), (_DMON, "%d %b %Y")):
        mask = s.notna() & s.str.match(pattern.pattern, na=False)
        if mask.any():
            out.loc[mask] = pd.to_datetime(s[mask], format=fmt, errors="coerce")
    return out


def parse_money(series: pd.Series) -> pd.Series:
    """'EGP 1,250.00' / '1,250 LE' / '1250' -> float. Blank, N/A and negatives -> NaN."""
    s = series.astype("string").str.strip()
    cleaned = s.str.replace(r"[^0-9.\-]", "", regex=True)
    values = pd.to_numeric(cleaned, errors="coerce")
    return values.where(values > 0)


def _standardise(series: pd.Series, canonical: list[str] | None = None) -> pd.Series:
    s = series.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    if canonical:
        lookup = {re.sub(r"[^a-z0-9]", "", c.lower()): c for c in canonical}
        key = s.str.lower().str.replace(r"[^a-z0-9]", "", regex=True)
        return key.map(lookup).fillna(s)
    return s.str.title()


def clean_claims(raw: pd.DataFrame, models: list[str], components: list[str],
                 regions: list[str]) -> tuple[pd.DataFrame, CleaningLog]:
    log = CleaningLog(rows_in=len(raw))
    df = raw.copy()

    before = df[["model", "component", "region", "status"]].copy()
    df["model"] = _standardise(df["model"], models)
    df["component"] = _standardise(df["component"], components)
    df["region"] = _standardise(df["region"], regions)
    df["status"] = _standardise(df["status"], ["Closed", "Open", "Rejected"])
    changed = (before.astype("string") != df[["model", "component", "region", "status"]].astype("string"))
    log.text_values_standardised = int(changed.to_numpy().sum())

    df["sale_date"] = parse_mixed_dates(df["sale_date"])
    df["failure_date"] = parse_mixed_dates(df["failure_date"])
    log.unparseable_dates = int(df[["sale_date", "failure_date"]].isna().any(axis=1).sum())
    df = df.dropna(subset=["sale_date", "failure_date"])

    log.failure_before_sale = int((df["failure_date"] < df["sale_date"]).sum())
    df = df[df["failure_date"] >= df["sale_date"]]

    df["repair_cost_egp"] = parse_money(df["repair_cost_egp"])
    log.costs_missing_or_invalid = int(df["repair_cost_egp"].isna().sum())

    n = len(df)
    df = df.drop_duplicates()
    log.exact_duplicates_removed = n - len(df)

    # a claim id must be unique after cleaning
    dup_ids = df["claim_id"].duplicated().sum()
    if dup_ids:
        df = df.drop_duplicates(subset="claim_id", keep="first")
        log.notes.append(f"{dup_ids} rows shared a claim_id with different values; first kept")

    df["days_to_failure"] = (df["failure_date"] - df["sale_date"]).dt.days
    df["sale_month"] = df["sale_date"].dt.to_period("M").dt.to_timestamp()
    df["failure_month"] = df["failure_date"].dt.to_period("M").dt.to_timestamp()
    log.rows_out = len(df)
    return df.reset_index(drop=True), log


# --------------------------------------------------------------------------- analysis
def cohort_rates(claims: pd.DataFrame, sales: pd.DataFrame) -> pd.DataFrame:
    """Claims within WINDOW_DAYS of sale per 1,000 units, by model x sale month."""
    sales = sales.copy()
    sales["sale_month"] = pd.to_datetime(sales["sale_month"])
    early = claims[claims["days_to_failure"] <= WINDOW_DAYS]
    counts = (early.groupby(["model", "sale_month"]).size().rename("early_claims").reset_index())
    out = sales.merge(counts, on=["model", "sale_month"], how="left")
    out["early_claims"] = out["early_claims"].fillna(0).astype(int)
    out["claims_per_1000"] = out["early_claims"] / out["units_sold"] * 1000
    out = out[out["sale_month"] <= MIN_COHORT_END].copy()  # complete windows only
    return out.sort_values(["model", "sale_month"]).reset_index(drop=True)


def flag_cohorts(rates: pd.DataFrame, threshold: float = ROBUST_Z_THRESHOLD) -> pd.DataFrame:
    """Robust z-score inside each model: 0.6745 * (x - median) / MAD."""
    out = rates.copy()

    def robust_z(x: pd.Series) -> pd.Series:
        med = x.median()
        mad = (x - med).abs().median()
        if mad == 0:
            return pd.Series(0.0, index=x.index)
        return 0.6745 * (x - med) / mad

    out["robust_z"] = out.groupby("model")["claims_per_1000"].transform(robust_z)

    # Second test: is the count unlikely under the model's normal rate? (Poisson upper tail)
    normal_rate = out.groupby("model")["claims_per_1000"].transform("median")
    expected = normal_rate * out["units_sold"] / 1000
    out["poisson_p"] = [poisson_sf(k, lam) for k, lam in zip(out["early_claims"], expected)]
    out["flagged"] = (out["robust_z"] >= threshold) & (out["poisson_p"] < POISSON_P_THRESHOLD)
    return out


def poisson_sf(k: int, lam: float) -> float:
    """P(X >= k) for X ~ Poisson(lam). Exact sum, fine for the small counts used here."""
    if lam <= 0:
        return 0.0 if k > 0 else 1.0
    term = cdf = np.exp(-lam)
    for i in range(1, int(k)):
        term *= lam / i
        cdf += term
    return float(max(0.0, 1.0 - cdf)) if k > 0 else 1.0


def pareto(claims: pd.DataFrame, by: str = "component") -> pd.DataFrame:
    g = (claims.groupby(by)
         .agg(claims=("claim_id", "count"),
              total_cost_egp=("repair_cost_egp", "sum"),
              median_cost_egp=("repair_cost_egp", "median"))
         .sort_values("claims", ascending=False))
    g["share_pct"] = g["claims"] / g["claims"].sum() * 100
    g["cumulative_pct"] = g["share_pct"].cumsum()
    return g.reset_index()


def flagged_root_cause(claims: pd.DataFrame, flagged: pd.DataFrame) -> pd.DataFrame:
    """For each flagged model/cohort, which component explains the excess?"""
    rows = []
    for _, f in flagged[flagged["flagged"]].iterrows():
        sub = claims[(claims["model"] == f["model"]) & (claims["sale_month"] == f["sale_month"])
                     & (claims["days_to_failure"] <= WINDOW_DAYS)]
        top = sub["component"].value_counts()
        if len(top):
            rows.append({"model": f["model"], "sale_month": f["sale_month"],
                         "early_claims": int(f["early_claims"]), "top_component": top.index[0],
                         "top_component_share_pct": round(top.iloc[0] / top.sum() * 100, 1)})
    return pd.DataFrame(rows)


def star_schema(claims: pd.DataFrame, sales: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Power BI-ready model: dim_model, dim_component, dim_region, dim_date, fact_claims, fact_sales."""
    sales = sales.copy()
    sales["sale_month"] = pd.to_datetime(sales["sale_month"])
    dims = {
        "dim_model": pd.DataFrame({"model": sorted(sales["model"].unique())}).reset_index(names="model_key"),
        "dim_component": pd.DataFrame({"component": sorted(claims["component"].unique())}).reset_index(names="component_key"),
        "dim_region": pd.DataFrame({"region": sorted(claims["region"].unique())}).reset_index(names="region_key"),
    }
    dates = pd.date_range(min(claims["sale_date"].min(), sales["sale_month"].min()),
                          claims["failure_date"].max(), freq="D")
    dims["dim_date"] = pd.DataFrame({
        "date": dates, "year": dates.year, "quarter": dates.quarter, "month": dates.month,
        "month_name": dates.strftime("%b"), "month_start": dates.to_period("M").to_timestamp(),
    })
    fact = (claims.merge(dims["dim_model"], on="model").merge(dims["dim_component"], on="component")
            .merge(dims["dim_region"], on="region"))
    fact = fact[["claim_id", "model_key", "component_key", "region_key", "sale_date", "failure_date",
                 "days_to_failure", "repair_cost_egp", "status"]]
    fact_sales = sales.merge(dims["dim_model"], on="model")[["model_key", "sale_month", "units_sold"]]
    return {**dims, "fact_claims": fact, "fact_sales": fact_sales}
