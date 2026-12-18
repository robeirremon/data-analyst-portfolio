import math
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cleaner import (clean, detect_day_first, merge_similar_labels, parse_dates,  # noqa: E402
                     parse_number, Report, snake_case)


@pytest.mark.parametrize("raw,expected", [
    ("EGP 1,200.50", 1200.5), ("1,250", 1250.0), ("1.250,50", 1250.5), ("(300)", -300.0),
    ("-45", -45.0), ("12%", 12.0), ("2,100", 2100.0), ("3,5", 3.5), (950, 950.0),
])
def test_parse_number_formats(raw, expected):
    assert parse_number(raw) == pytest.approx(expected)


@pytest.mark.parametrize("raw", ["N/A", "-", "null", "", None, "abc", "1,10O"])
def test_parse_number_returns_nan_for_non_numbers(raw):
    assert math.isnan(parse_number(raw))


def test_similar_but_common_categories_are_not_merged():
    s = pd.Series(["Active"] * 7 + ["Inactive"] * 4)
    out, mapping = merge_similar_labels(s)
    assert mapping == {} and set(out) == {"Active", "Inactive"}


def test_snake_case():
    assert snake_case(" Total Revenue ") == "total_revenue"
    assert snake_case("SignupDate") == "signup_date"
    assert snake_case("Customer ID") == "customer_id"


def test_day_first_is_detected_from_the_whole_column():
    assert detect_day_first(["06/01/2025", "13/01/2025"]) is True
    assert detect_day_first(["01/13/2025", "02/03/2025"]) is False
    assert detect_day_first(["01/02/2025", "03/04/2025"]) is None


def test_dates_use_one_convention_per_column_and_flag_ambiguity():
    r = Report()
    out = parse_dates(pd.Series(["06/01/2025", "13/01/2025", "2025-02-01", "bad"]), r, "d")
    assert out.iloc[0] == pd.Timestamp("2025-01-06")          # day-first, learned from 13/01
    assert out.iloc[2] == pd.Timestamp("2025-02-01")
    assert pd.isna(out.iloc[3]) and any("could not be read" in p for p in r.problems)

    r2 = Report()
    parse_dates(pd.Series(["01/02/2025", "03/04/2025"]), r2, "d")
    assert any("day-first was assumed" in p for p in r2.problems)


def test_merge_similar_labels_maps_typos_to_the_common_spelling():
    s = pd.Series(["Cairo"] * 5 + ["cairo ", "Cario", "Delta", "Delta", "Alexandria"])
    out, mapping = merge_similar_labels(s)
    assert set(out) == {"Cairo", "Delta", "Alexandria"}
    assert mapping.get("Cario") == "Cairo"


def test_end_to_end_on_the_sample_file():
    raw = pd.read_csv(ROOT / "sample" / "messy_customers.csv", dtype=object, keep_default_na=False)
    df, report = clean(raw)
    assert len(raw) == 13 and len(df) == 12                    # 1 exact duplicate removed
    assert list(df.columns) == ["customer_id", "customer_name", "signup_date", "region", "total_revenue", "status"]
    assert df["region"].dropna().nunique() == 4                # Cairo/cairo/Cario/Cairoo merged, etc.
    assert df["status"].dropna().nunique() == 2                # Active / Inactive
    assert df.loc[df.customer_id == "1003", "signup_date"].iloc[0] == pd.Timestamp("2025-01-13")
    assert df.loc[df.customer_id == "1003", "total_revenue"].iloc[0] == -300
    assert df.loc[df.customer_id == "1005", "total_revenue"].iloc[0] == 1250.5
    assert pd.isna(df.loc[df.customer_id == "1012", "total_revenue"]).all()   # "1,10O" has a letter O
    assert any("total_revenue" in p and "not numbers" in p for p in report.problems)
    assert any("identical except for `customer_id`" in p for p in report.problems)   # 1001 vs 1007 kept but flagged
    assert not any("Active" in m and "Inactive" in m for m in report.steps)          # real categories not merged
