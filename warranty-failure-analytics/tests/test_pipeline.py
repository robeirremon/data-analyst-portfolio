import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from generate_data import COMPONENTS, MODELS, REGIONS  # noqa: E402
from pipeline import (clean_claims, cohort_rates, flag_cohorts, parse_mixed_dates,  # noqa: E402
                      parse_money, pareto, poisson_sf)


def test_parse_mixed_dates_never_swaps_day_and_month():
    s = pd.Series(["2025-03-04", "04/03/2025", "04 Mar 2025", " 2025-03-04 ", "garbage", None])
    out = parse_mixed_dates(s)
    expected = pd.Timestamp("2025-03-04")
    assert list(out.iloc[:4]) == [expected] * 4
    assert out.iloc[4:].isna().all()


def test_parse_money_handles_currency_text_and_invalid_values():
    s = pd.Series(["1250.00", "EGP 1,250.00", "1,250 LE", "", "N/A", "-1", None])
    out = parse_money(s)
    assert list(out.iloc[:3]) == [1250.0] * 3
    assert out.iloc[3:].isna().all()


def test_poisson_sf_matches_known_values():
    assert abs(poisson_sf(1, 2.0) - (1 - np.exp(-2.0))) < 1e-12
    assert poisson_sf(0, 5.0) == 1.0
    assert abs(poisson_sf(3, 1.0) - 0.0803013970713942) < 1e-9


def _raw():
    return pd.DataFrame({
        "claim_id": ["C1", "C2", "C2", "C3", "C4"],
        "model": ["fan-16-desk ", "FAN 18 STAND", "FAN 18 STAND", "MIX-HAND-300", "BLN-1000"],
        "component": ["capacitor", "MOTOR", "MOTOR", " switch ", "Motor"],
        "sale_date": ["2025-01-10", "10/01/2025", "10/01/2025", "2025-01-10", "2025-01-10"],
        "failure_date": ["2025-02-10", "2025-03-10", "2025-03-10", "2025-02-01", "2024-12-01"],
        "region": ["cairo", "GIZA", "GIZA", "alexandria", "Cairo"],
        "repair_cost_egp": ["EGP 120.00", "650", "650", "", "100"],
        "status": ["closed", "Open", "Open", "REJECTED", "Closed"],
    })


def test_clean_claims_standardises_dedupes_and_drops_impossible_rows():
    clean, log = clean_claims(_raw(), list(MODELS), COMPONENTS, REGIONS)
    assert log.exact_duplicates_removed == 1
    assert log.failure_before_sale == 1            # C4 failed before it was sold
    assert len(clean) == 3 and clean["claim_id"].is_unique
    assert set(clean["model"]) == {"FAN-16-DESK", "FAN-18-STAND", "MIX-HAND-300"}
    assert set(clean["component"]) == {"Capacitor", "Motor", "Switch"}
    assert clean.loc[clean.claim_id == "C3", "repair_cost_egp"].isna().all()


def test_flag_cohorts_finds_only_the_real_spike():
    months = pd.date_range("2024-01-01", periods=12, freq="MS")
    rng = np.random.default_rng(1)
    rows = []
    for m in months:
        units = 1500
        claims = rng.poisson(15 * units / 1000)
        if m == months[6]:
            claims = 90
        rows.append({"model": "X", "sale_month": m, "units_sold": units, "early_claims": claims,
                     "claims_per_1000": claims / units * 1000})
    out = flag_cohorts(pd.DataFrame(rows))
    assert list(out.loc[out.flagged, "sale_month"]) == [months[6]]


def test_pareto_shares_sum_to_100():
    claims = pd.DataFrame({"claim_id": range(6), "component": list("AAABBC"),
                           "repair_cost_egp": [1, 2, 3, 4, 5, 6]})
    p = pareto(claims)
    assert abs(p["share_pct"].sum() - 100) < 1e-9
    assert p["cumulative_pct"].iloc[-1] == 100
