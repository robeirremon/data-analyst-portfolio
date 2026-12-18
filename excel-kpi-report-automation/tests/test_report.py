import shutil
import subprocess
import sys
import warnings
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from build_report import build  # noqa: E402
from generate_sales_data import generate  # noqa: E402

warnings.filterwarnings("ignore")
HAS_LO = shutil.which("soffice") is not None


@pytest.fixture(scope="module")
def sales():
    return generate(seed=7, orders=400)


def _recalc(xlsx: Path, outdir: Path) -> openpyxl.Workbook:
    """Strip cached values (openpyxl drops them) and let LibreOffice calculate every formula."""
    bare = outdir / "bare.xlsx"
    openpyxl.load_workbook(xlsx).save(bare)
    subprocess.run(["soffice", "--headless", "--calc", "--convert-to", "xlsx", "--outdir", str(outdir / "lo"),
                    str(bare)], check=True, capture_output=True, timeout=180)
    return openpyxl.load_workbook(outdir / "lo" / "bare.xlsx", data_only=True)


def test_workbook_structure_and_live_formulas(sales, tmp_path):
    path = tmp_path / "r.xlsx"
    build(sales, path)
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == ["Dashboard", "Data", "About"]
    d = wb["Dashboard"]
    assert str(d["A7"].value).startswith("=SUMIFS(")          # KPI is a formula, not a pasted number
    assert wb["Data"]["L2"].value == "=H2*I2*(1-J2)"
    assert d.data_validations.dataValidation, "region dropdown is missing"
    assert d["B4"].value == "All"


@pytest.mark.skipif(not HAS_LO, reason="LibreOffice not installed")
@pytest.mark.parametrize("region", ["All", "Cairo"])
def test_kpis_match_pandas_after_recalculation(sales, tmp_path, region):
    path = tmp_path / "r.xlsx"
    build(sales, path)
    wb = openpyxl.load_workbook(path)
    wb["Dashboard"]["B4"] = region
    wb.save(path)
    d = _recalc(path, tmp_path)["Dashboard"]

    df = sales if region == "All" else sales[sales["region"] == region]
    rev = (df.units * df.unit_price * (1 - df.discount_pct))
    profit = rev - df.units * df.unit_cost
    assert d["A7"].value == pytest.approx(rev.sum(), rel=1e-9)        # Revenue card
    assert d["B7"].value == pytest.approx(profit.sum(), rel=1e-9)     # Profit card
    assert d["D7"].value == len(df)                                    # Orders card
    assert d["B23"].value == pytest.approx(rev.sum(), rel=1e-9)   # monthly table total == KPI
    errors = [c.coordinate for ws in _recalc(path, tmp_path) for row in ws.iter_rows() for c in row
              if isinstance(c.value, str) and c.value.startswith("#")]
    assert errors == []
