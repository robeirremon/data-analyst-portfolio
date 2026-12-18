"""Render sample/before_after.png: the raw sample file next to the cleaned result."""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cleaner import clean  # noqa: E402

raw = pd.read_csv(ROOT / "sample" / "messy_customers.csv", dtype=object, keep_default_na=False)
cleaned, report = clean(raw)
cleaned["signup_date"] = cleaned["signup_date"].dt.strftime("%Y-%m-%d").fillna("(blank)")
cleaned = cleaned.fillna("(blank)")
cols = ["Signup Date", "Region", "Total Revenue"]
ccols = ["signup_date", "region", "total_revenue"]

fig, axes = plt.subplots(1, 2, figsize=(11, 5.6))
for ax, (title, df, c, color) in zip(axes, [("BEFORE: raw export", raw.head(12), cols, "#B42318"),
                                           ("AFTER: cleaned + reported", cleaned.head(12), ccols, "#067647")]):
    ax.axis("off")
    ax.set_title(title, fontweight="bold", color=color, fontsize=13)
    body = df[c].astype(str).values.tolist()
    tbl = ax.table(cellText=body, colLabels=c, loc="center", cellLoc="left")
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(9)
    tbl.scale(1, 1.5)
    for (r, _), cell in tbl.get_celld().items():
        cell.set_edgecolor("#D0D5DD")
        if r == 0:
            cell.set_facecolor("#1F3A5F")
            cell.set_text_props(color="white", fontweight="bold")
fig.suptitle("messy-data-cleaner: every change is logged (sample data is synthetic)", fontsize=11, y=0.04)
fig.tight_layout(rect=(0, 0.06, 1, 1))
fig.savefig(ROOT / "sample" / "before_after.png", dpi=130)
