"""Build a monthly KPI report workbook from a sales-orders CSV.

The workbook is LIVE: every KPI on the Dashboard is an Excel formula over the Data sheet, so a
user can change the region dropdown or paste new rows and the numbers update without Python.

    python src/build_report.py --data data/sales_orders.csv --out outputs/monthly_kpi_report.xlsx
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
import xlsxwriter

NAVY, ORANGE, LIGHT, GREY = "#1F3A5F", "#D9622B", "#EEF2F7", "#6B7280"
DATA_COLS = ["Order ID", "Order Date", "Month", "Region", "Product", "Category", "Sales Rep",
             "Units", "Unit Price", "Discount %", "Unit Cost", "Revenue", "Cost", "Profit"]
# column letters in the Data sheet
C_MONTH, C_REGION, C_PRODUCT, C_REV, C_COST, C_PROFIT, C_UNITS = "C", "D", "E", "L", "M", "N", "H"


def build(df: pd.DataFrame, out_path: str | Path) -> None:
    df = df.copy()
    df["order_date"] = pd.to_datetime(df["order_date"])
    df = df.sort_values("order_date").reset_index(drop=True)
    n = len(df)
    last = n + 1  # last data row (1-based, header is row 1)

    wb = xlsxwriter.Workbook(str(out_path))
    f = {
        "title": wb.add_format({"bold": True, "font_size": 20, "font_color": NAVY}),
        "sub": wb.add_format({"font_color": GREY, "italic": True}),
        "hdr": wb.add_format({"bold": True, "bg_color": NAVY, "font_color": "white", "border": 1, "align": "center"}),
        "text": wb.add_format({"border": 1}),
        "int": wb.add_format({"num_format": "#,##0", "border": 1}),
        "money": wb.add_format({"num_format": "#,##0", "border": 1}),
        "pct": wb.add_format({"num_format": "0.0%", "border": 1}),
        "date": wb.add_format({"num_format": "dd-mmm-yyyy", "border": 1}),
        "month": wb.add_format({"num_format": "mmm yyyy", "border": 1, "align": "left"}),
        "kpi_lbl": wb.add_format({"font_color": GREY, "bg_color": LIGHT, "align": "center", "top": 1, "left": 1, "right": 1}),
        "kpi_money": wb.add_format({"bold": True, "font_size": 18, "font_color": NAVY, "bg_color": LIGHT,
                                    "align": "center", "num_format": "#,##0", "bottom": 1, "left": 1, "right": 1}),
        "kpi_pct": wb.add_format({"bold": True, "font_size": 18, "font_color": NAVY, "bg_color": LIGHT,
                                  "align": "center", "num_format": "0.0%", "bottom": 1, "left": 1, "right": 1}),
        "input": wb.add_format({"bold": True, "bg_color": "#FFF4EC", "border": 2, "border_color": ORANGE}),
        "note": wb.add_format({"font_color": GREY, "font_size": 9}),
        "tot": wb.add_format({"bold": True, "top": 2, "num_format": "#,##0"}),
        "totpct": wb.add_format({"bold": True, "top": 2, "num_format": "0.0%"}),
        "totlbl": wb.add_format({"bold": True, "top": 2}),
    }

    dash = wb.add_worksheet("Dashboard")
    data = wb.add_worksheet("Data")
    about = wb.add_worksheet("About")

    # ------------------------------------------------------------------ Data sheet
    for c, name in enumerate(DATA_COLS):
        data.write(0, c, name, f["hdr"])
    for i, r in df.iterrows():
        row = i + 1
        x = row + 1  # Excel row number
        data.write(row, 0, r["order_id"], f["text"])
        data.write_datetime(row, 1, r["order_date"].to_pydatetime(), f["date"])
        data.write_formula(row, 2, f"=DATE(YEAR(B{x}),MONTH(B{x}),1)", f["month"],
                           r["order_date"].replace(day=1).to_pydatetime())
        data.write(row, 3, r["region"], f["text"])
        data.write(row, 4, r["product"], f["text"])
        data.write(row, 5, r["category"], f["text"])
        data.write(row, 6, r["sales_rep"], f["text"])
        data.write_number(row, 7, int(r["units"]), f["int"])
        data.write_number(row, 8, float(r["unit_price"]), f["money"])
        data.write_number(row, 9, float(r["discount_pct"]), f["pct"])
        data.write_number(row, 10, float(r["unit_cost"]), f["money"])
        rev = r["units"] * r["unit_price"] * (1 - r["discount_pct"])
        cost = r["units"] * r["unit_cost"]
        data.write_formula(row, 11, f"=H{x}*I{x}*(1-J{x})", f["money"], rev)
        data.write_formula(row, 12, f"=H{x}*K{x}", f["money"], cost)
        data.write_formula(row, 13, f"=L{x}-M{x}", f["money"], rev - cost)
    data.freeze_panes(1, 0)
    data.autofilter(0, 0, n, len(DATA_COLS) - 1)
    data.set_column("A:A", 15)
    data.set_column("B:C", 13)
    data.set_column("D:G", 16)
    data.set_column("H:N", 12)

    def rng(col: str) -> str:
        return f"Data!${col}$2:${col}${last}"

    # ------------------------------------------------------------------ Dashboard
    dash.hide_gridlines(2)
    dash.set_column("A:A", 20)
    dash.set_column("B:F", 17)
    dash.set_column("G:G", 4)
    dash.set_column("H:K", 17)
    dash.set_landscape()
    dash.fit_to_pages(1, 1)
    dash.set_paper(9)
    dash.write("A1", "Monthly KPI report", f["title"])
    dash.write("A2", "Sample project - synthetic data. Change the region in the orange cell; everything recalculates.", f["sub"])
    dash.write("A4", "Region filter:", wb.add_format({"bold": True}))
    dash.write("B4", "All", f["input"])
    regions = sorted(df["region"].unique())
    dash.data_validation("B4", {"validate": "list", "source": ["All"] + regions,
                                "input_title": "Region", "input_message": "Pick a region or All"})
    dash.write_formula("C4", '=IF(B4="All","*",B4)', f["note"], "*")
    dash.write("D4", "<- criteria used by the formulas (wildcard when All)", f["note"])

    crit = "$C$4"
    rev_all = f"SUMIFS({rng(C_REV)},{rng(C_REGION)},{crit})"
    profit_all = f"SUMIFS({rng(C_PROFIT)},{rng(C_REGION)},{crit})"
    orders_all = f"COUNTIFS({rng(C_REGION)},{crit})"
    total_rev = float((df["units"] * df["unit_price"] * (1 - df["discount_pct"])).sum())
    total_profit = total_rev - float((df["units"] * df["unit_cost"]).sum())

    cards = [
        ("Revenue (EGP)", f"={rev_all}", "kpi_money", total_rev),
        ("Profit (EGP)", f"={profit_all}", "kpi_money", total_profit),
        ("Profit margin", f"=IFERROR({profit_all}/{rev_all},0)", "kpi_pct", total_profit / total_rev),
        ("Orders", f"={orders_all}", "kpi_money", n),
        ("Avg order value", f"=IFERROR({rev_all}/{orders_all},0)", "kpi_money", total_rev / n),
    ]
    for i, (label, formula, fmt, val) in enumerate(cards):
        dash.write(5, i + 1 - 1 + 0, label, f["kpi_lbl"])
        dash.write_formula(6, i, formula, f[fmt], val)
    dash.set_row(6, 30)

    # monthly table
    r0 = 9
    for c, h in enumerate(["Month", "Revenue", "Profit", "Margin %", "MoM revenue %"]):
        dash.write(r0, c, h, f["hdr"])
    months = pd.date_range(f"{df['order_date'].dt.year.min()}-01-01", periods=12, freq="MS")
    prev_rev = None
    for i, m in enumerate(months):
        r = r0 + 1 + i
        x = r + 1
        sel = df[df["order_date"].dt.to_period("M") == m.to_period("M")]
        rev = float((sel["units"] * sel["unit_price"] * (1 - sel["discount_pct"])).sum())
        prof = rev - float((sel["units"] * sel["unit_cost"]).sum())
        dash.write_datetime(r, 0, m.to_pydatetime(), f["month"])
        dash.write_formula(r, 1, f"=SUMIFS({rng(C_REV)},{rng(C_MONTH)},$A{x},{rng(C_REGION)},{crit})", f["money"], rev)
        dash.write_formula(r, 2, f"=SUMIFS({rng(C_PROFIT)},{rng(C_MONTH)},$A{x},{rng(C_REGION)},{crit})", f["money"], prof)
        dash.write_formula(r, 3, f"=IFERROR(C{x}/B{x},0)", f["pct"], prof / rev if rev else 0)
        if i == 0:
            dash.write(r, 4, "", f["text"])
        else:
            mom = (rev / prev_rev - 1) if prev_rev else 0
            dash.write_formula(r, 4, f"=IFERROR(B{x}/B{x - 1}-1,0)", f["pct"], mom)
        prev_rev = rev
    tot = r0 + 13          # 0-based row index of the Total row (right under December)
    x_tot = tot + 1        # its Excel row number
    first, lastm = r0 + 2, r0 + 13   # Excel rows of January and December
    dash.write(tot, 0, "Total", f["totlbl"])
    dash.write_formula(tot, 1, f"=SUM(B{first}:B{lastm})", f["tot"], total_rev)
    dash.write_formula(tot, 2, f"=SUM(C{first}:C{lastm})", f["tot"], total_profit)
    dash.write_formula(tot, 3, f"=IFERROR(C{x_tot}/B{x_tot},0)", f["totpct"], total_profit / total_rev)
    dash.write(tot, 4, "", f["totlbl"])
    dash.conditional_format(r0 + 2, 4, r0 + 12, 4, {"type": "cell", "criteria": "<", "value": 0,
                                                     "format": wb.add_format({"font_color": "#B42318"})})
    dash.conditional_format(r0 + 2, 4, r0 + 12, 4, {"type": "cell", "criteria": ">=", "value": 0,
                                                     "format": wb.add_format({"font_color": "#067647"})})
    dash.conditional_format(r0 + 1, 1, r0 + 12, 1, {"type": "data_bar", "bar_color": "#9DB4D3", "bar_solid": True})

    # region table (all regions, ignores the filter on purpose)
    for c, h in enumerate(["Region", "Revenue", "Profit", "Margin %"]):
        dash.write(r0, 7 + c, h, f["hdr"])
    for i, reg in enumerate(regions):
        r = r0 + 1 + i
        x = r + 1
        sel = df[df["region"] == reg]
        rev = float((sel["units"] * sel["unit_price"] * (1 - sel["discount_pct"])).sum())
        prof = rev - float((sel["units"] * sel["unit_cost"]).sum())
        dash.write(r, 7, reg, f["text"])
        dash.write_formula(r, 8, f"=SUMIFS({rng(C_REV)},{rng(C_REGION)},$H{x})", f["money"], rev)
        dash.write_formula(r, 9, f"=SUMIFS({rng(C_PROFIT)},{rng(C_REGION)},$H{x})", f["money"], prof)
        dash.write_formula(r, 10, f"=IFERROR(J{x}/I{x},0)", f["pct"], prof / rev)
    reg_last = r0 + len(regions)
    dash.write(reg_last + 1, 7, "All regions - not affected by the filter", f["note"])

    # product table (top products by revenue overall; ranking fixed at build time, values are live formulas)
    p0 = reg_last + 4
    for c, h in enumerate(["Product", "Revenue", "Units", "Margin %"]):
        dash.write(p0, 7 + c, h, f["hdr"])
    df["rev"] = df["units"] * df["unit_price"] * (1 - df["discount_pct"])
    prod_order = df.groupby("product")["rev"].sum().sort_values(ascending=False).index.tolist()
    for i, prod in enumerate(prod_order):
        r = p0 + 1 + i
        x = r + 1
        sel = df[df["product"] == prod]
        rev = float(sel["rev"].sum())
        prof = rev - float((sel["units"] * sel["unit_cost"]).sum())
        dash.write(r, 7, prod, f["text"])
        dash.write_formula(r, 8, f"=SUMIFS({rng(C_REV)},{rng(C_PRODUCT)},$H{x},{rng(C_REGION)},{crit})", f["money"], rev)
        dash.write_formula(r, 9, f"=SUMIFS({rng(C_UNITS)},{rng(C_PRODUCT)},$H{x},{rng(C_REGION)},{crit})", f["int"],
                           int(sel["units"].sum()))
        dash.write_formula(r, 10, f"=IFERROR(SUMIFS({rng(C_PROFIT)},{rng(C_PRODUCT)},$H{x},{rng(C_REGION)},{crit})/I{x},0)",
                           f["pct"], prof / rev)
    prod_last = p0 + len(prod_order)
    dash.conditional_format(p0 + 1, 8, prod_last, 8, {"type": "data_bar", "bar_color": "#F0B89C", "bar_solid": True})

    # charts
    ch = wb.add_chart({"type": "column"})
    ch.add_series({"name": "Revenue", "categories": f"=Dashboard!$A${first}:$A${lastm}",
                   "values": f"=Dashboard!$B${first}:$B${lastm}", "fill": {"color": NAVY}})
    line = wb.add_chart({"type": "line"})
    line.add_series({"name": "Margin %", "categories": f"=Dashboard!$A${first}:$A${lastm}",
                     "values": f"=Dashboard!$D${first}:$D${lastm}", "y2_axis": True,
                     "line": {"color": ORANGE, "width": 2.25}})
    ch.combine(line)
    ch.set_title({"name": "Revenue and margin by month"})
    ch.set_y_axis({"num_format": "#,##0", "major_gridlines": {"visible": True, "line": {"color": "#E5E7EB"}}})
    line.set_y2_axis({"num_format": "0%"})
    ch.set_x_axis({"num_format": "mmm"})
    ch.set_legend({"position": "bottom"})
    ch.set_size({"width": 620, "height": 300})
    chart_row = max(tot, prod_last) + 2
    dash.insert_chart(chart_row, 0, ch)

    ch2 = wb.add_chart({"type": "bar"})
    ch2.add_series({"name": "Revenue", "categories": f"=Dashboard!$H${r0 + 2}:$H${reg_last + 1}",
                    "values": f"=Dashboard!$I${r0 + 2}:$I${reg_last + 1}", "fill": {"color": ORANGE}})
    ch2.set_title({"name": "Revenue by region (EGP million)"})
    ch2.set_x_axis({"num_format": '#,##0,,"M"', "major_gridlines": {"visible": True, "line": {"color": "#E5E7EB"}}})
    ch2.set_legend({"none": True})
    ch2.set_size({"width": 430, "height": 300})
    dash.insert_chart(chart_row, 7, ch2)

    # ------------------------------------------------------------------ About
    about.set_column("A:A", 110)
    lines = [
        ("About this workbook", f["title"]),
        ("Sample project with SYNTHETIC data generated by src/generate_sales_data.py. Not real company data.", f["text"]),
        ("", f["text"]),
        ("How it works", wb.add_format({"bold": True})),
        ("- Data sheet: one row per order. Month, Revenue, Cost and Profit are formulas.", f["note"]),
        ("- Dashboard: every KPI is a SUMIFS/COUNTIFS formula over the Data sheet. The orange cell filters by region.", f["note"]),
        ("- To refresh: paste new rows at the bottom of Data and extend the ranges, or re-run build_report.py.", f["note"]),
        ("- Product ranking is fixed at build time (sorted by revenue); its values are live formulas.", f["note"]),
    ]
    for i, (text, fmt) in enumerate(lines):
        about.write(i, 0, text, fmt)

    dash.activate()
    wb.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", default="data/sales_orders.csv")
    ap.add_argument("--out", default="outputs/monthly_kpi_report.xlsx")
    args = ap.parse_args()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    build(pd.read_csv(args.data, parse_dates=["order_date"]), args.out)
    print(f"written {args.out}")


if __name__ == "__main__":
    main()
