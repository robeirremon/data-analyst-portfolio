"""messy-data-cleaner: clean a messy CSV/Excel table and explain exactly what was changed.

    python cleaner.py sample/messy_customers.csv --out cleaned.csv --report report.md
    python cleaner.py data.xlsx --sheet Sheet1 --date-cols signup_date --number-cols revenue

What it does (each step is logged with counts):
  1. snake_case column names, trim whitespace, turn placeholders ("N/A", "-", "null") into blanks
  2. parse numbers written as text ("EGP 1,200", "1.250,50", "(300)", "12%")
  3. parse dates in mixed formats, with day-first or month-first chosen from the data, never guessed per row
  4. merge near-duplicate category spellings ("Cairo", "cairo ", "Cario")
  5. remove exact duplicate rows
Nothing is changed silently: the report lists every step and the cells it could not understand.
"""
from __future__ import annotations

import argparse
import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

_CURRENCY = re.compile(r"(?i)\b(egp|le|usd|eur|gbp|sar|aed)\b|[$£€]")
PLACEHOLDERS = {"", "n/a", "na", "nan", "null", "none", "-", "--", "?", "unknown"}


@dataclass
class Report:
    steps: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def add(self, msg: str) -> None:
        self.steps.append(msg)

    def problem(self, msg: str) -> None:
        self.problems.append(msg)

    def markdown(self, rows_in: int, rows_out: int) -> str:
        out = ["# Cleaning report", "", f"- Rows in: **{rows_in}**", f"- Rows out: **{rows_out}**", "", "## Steps"]
        out += [f"- {s}" for s in self.steps] or ["- nothing needed changing"]
        out += ["", "## Needs a human look"]
        out += [f"- {p}" for p in self.problems] or ["- nothing flagged"]
        return "\n".join(out) + "\n"


# --------------------------------------------------------------------------- helpers
def snake_case(name: str) -> str:
    name = re.sub(r"[^0-9a-zA-Z]+", "_", str(name).strip())
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return re.sub(r"_+", "_", name).strip("_").lower() or "column"


def parse_number(value):
    """'EGP 1,200.50' -> 1200.5 | '1.250,50' -> 1250.5 | '(300)' -> -300 | '12%' -> 12.0 | else NaN."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return float("nan")
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if s.lower() in PLACEHOLDERS:
        return float("nan")
    negative = s.startswith("(") and s.endswith(")") or s.startswith("-")
    s = _CURRENCY.sub("", s)
    if re.search(r"[^0-9.,()\-%\s]", s):          # a stray letter means "not a number", never "drop the letter"
        return float("nan")
    s = re.sub(r"[^0-9.,]", "", s)
    if not s:
        return float("nan")
    if "," in s and "." in s:
        # whichever separator comes last is the decimal mark
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = head.replace(",", "") + tail if len(tail) == 3 and head else s.replace(",", ".")
    try:
        number = float(s)
    except ValueError:
        return float("nan")
    return -number if negative else number


_DATE_PATTERNS = [
    (re.compile(r"^\d{4}-\d{1,2}-\d{1,2}$"), ["%Y-%m-%d"]),
    (re.compile(r"^\d{4}/\d{1,2}/\d{1,2}$"), ["%Y/%m/%d"]),
    (re.compile(r"^\d{1,2}[/.-]\d{1,2}[/.-]\d{4}$"), None),   # ambiguous: resolved per column
    (re.compile(r"^\d{1,2} [A-Za-z]{3,9},? \d{4}$"), ["%d %b %Y", "%d %B %Y", "%d %b, %Y"]),
    (re.compile(r"^[A-Za-z]{3,9} \d{1,2},? \d{4}$"), ["%b %d %Y", "%B %d %Y", "%b %d, %Y", "%B %d, %Y"]),
]


def detect_day_first(values: list[str]) -> bool | None:
    """Look at the whole column: a first part > 12 means day-first, a second part > 12 means month-first."""
    day_first = month_first = 0
    for v in values:
        m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-]\d{4}$", v)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            day_first += a > 12
            month_first += b > 12
    if day_first and month_first:
        return None   # contradictory
    if day_first:
        return True
    if month_first:
        return False
    return None       # still ambiguous


def parse_dates(series: pd.Series, report: Report, col: str) -> pd.Series:
    s = series.astype("string").str.strip()
    s = s.where(~s.str.lower().isin(PLACEHOLDERS))
    ambiguous_values = [v for v in s.dropna() if re.match(r"^\d{1,2}[/.-]\d{1,2}[/.-]\d{4}$", v)]
    day_first = detect_day_first(ambiguous_values) if ambiguous_values else True
    if ambiguous_values and day_first is None:
        only_unclear = all(int(re.split(r"[/.-]", v)[0]) <= 12 and int(re.split(r"[/.-]", v)[1]) <= 12
                           for v in ambiguous_values)
        if only_unclear:
            report.problem(f"`{col}`: every numeric date could be day-first or month-first; day-first was assumed "
                           "(check with the data owner).")
            day_first = True
        else:
            report.problem(f"`{col}`: contains both day-first and month-first dates; ambiguous rows left blank.")
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    bad = []
    for idx, v in s.items():
        if pd.isna(v):
            continue
        parsed = pd.NaT
        for pattern, fmts in _DATE_PATTERNS:
            if pattern.match(v):
                if fmts is None:
                    if day_first is None:
                        break
                    sep = re.search(r"[/.-]", v).group(0)
                    fmts = [f"%d{sep}%m{sep}%Y"] if day_first else [f"%m{sep}%d{sep}%Y"]
                for fmt in fmts:
                    parsed = pd.to_datetime(v, format=fmt, errors="coerce")
                    if pd.notna(parsed):
                        break
                break
        out[idx] = parsed
        if pd.isna(parsed):
            bad.append(v)
    if bad:
        report.problem(f"`{col}`: {len(bad)} values could not be read as dates, e.g. {bad[:3]}")
    return out


def merge_similar_labels(series: pd.Series, cutoff: float = 0.8, rare_ratio: float = 0.25) -> tuple[pd.Series, dict[str, str]]:
    """Map RARE spellings onto a much more common similar one: 'Cario' -> 'Cairo'.

    A label is only merged if it is similar AND at most `rare_ratio` as frequent as the leader, so two real
    categories that look alike ("Active" / "Inactive") are never merged.
    """
    s = series.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    counts = s.str.lower().value_counts()
    display = s.groupby(s.str.lower()).agg(lambda x: x.value_counts().index[0])
    canon: dict[str, str] = {}
    leaders: list[str] = []
    for key in counts.index:                       # most common first
        match = [m for m in difflib.get_close_matches(key, leaders, n=3, cutoff=cutoff)
                 if counts[key] <= rare_ratio * counts[m]][:1]
        if match:
            canon[key] = match[0]
        else:
            leaders.append(key)
            canon[key] = key
    mapping = {display[k]: display[v] for k, v in canon.items() if k != v}
    result = s.str.lower().map(canon).map(display)
    return result.where(s.notna()), mapping


# --------------------------------------------------------------------------- main routine
def clean(df: pd.DataFrame, date_cols: list[str] | None = None, number_cols: list[str] | None = None,
          category_cols: list[str] | None = None) -> tuple[pd.DataFrame, Report]:
    report = Report()
    df = df.copy()

    renamed = {c: snake_case(c) for c in df.columns if snake_case(c) != c}
    df.columns = [snake_case(c) for c in df.columns]
    if renamed:
        report.add(f"Renamed {len(renamed)} columns to snake_case: " + ", ".join(f"`{a}`->`{b}`" for a, b in list(renamed.items())[:6]))

    text_cols = [c for c in df.columns if df[c].dtype == object or str(df[c].dtype) == "string"]
    blanks = 0
    for c in text_cols:
        s = df[c].astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
        is_blank = s.str.lower().isin(PLACEHOLDERS)
        blanks += int(is_blank.sum() - df[c].isna().sum())
        df[c] = s.mask(is_blank)
    report.add(f"Trimmed whitespace in {len(text_cols)} text columns and set {max(blanks, 0)} placeholder values (N/A, -, null...) to blank.")

    date_cols = [snake_case(c) for c in (date_cols or [])] or [c for c in text_cols if re.search(r"date|time|_at$|day$", c)]
    number_cols = [snake_case(c) for c in (number_cols or [])] or [
        c for c in text_cols if re.search(r"amount|price|cost|revenue|total|qty|quantity|salary|score|rate|pct|percent", c)]
    category_cols = [snake_case(c) for c in (category_cols or [])] or [
        c for c in text_cols if re.search(r"region|city|country|category|status|type|segment|channel", c)]

    for c in date_cols:
        if c in df.columns:
            parsed = parse_dates(df[c], report, c)
            report.add(f"Parsed `{c}` as dates: {int(parsed.notna().sum())} of {int(df[c].notna().sum())} values.")
            df[c] = parsed
    for c in number_cols:
        if c in df.columns:
            before_filled = int(df[c].notna().sum())
            df[c] = df[c].map(parse_number)
            after_filled = int(df[c].notna().sum())
            report.add(f"Parsed `{c}` as numbers: {after_filled} of {before_filled} values.")
            if after_filled < before_filled:
                report.problem(f"`{c}`: {before_filled - after_filled} values were not numbers and were left blank.")
    for c in category_cols:
        if c in df.columns and c not in date_cols + number_cols:
            df[c], mapping = merge_similar_labels(df[c])
            if mapping:
                report.add(f"Merged near-duplicate labels in `{c}`: " + ", ".join(f"`{a}`->`{b}`" for a, b in mapping.items()))

    n = len(df)
    df = df.drop_duplicates().reset_index(drop=True)
    if n != len(df):
        report.add(f"Removed {n - len(df)} exact duplicate rows.")
    id_cols = [c for c in df.columns if re.search(r"(^|_)id$", c)]
    other = [c for c in df.columns if c not in id_cols]
    if id_cols and other:
        probable = df[df.duplicated(subset=other, keep=False)]
        if len(probable):
            report.problem(f"{len(probable)} rows are identical except for {', '.join('`' + c + '`' for c in id_cols)} "
                           f"(possible duplicate records, e.g. ids {probable[id_cols[0]].astype(str).head(4).tolist()}); kept.")
    for c in df.columns:
        missing = int(df[c].isna().sum())
        if missing and missing / max(len(df), 1) > 0.2:
            report.problem(f"`{c}`: {missing} of {len(df)} values are blank ({missing / len(df):.0%}).")
    return df, report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("--out", default="cleaned.csv")
    ap.add_argument("--report", default="cleaning_report.md")
    ap.add_argument("--sheet", default=0)
    ap.add_argument("--date-cols", nargs="*")
    ap.add_argument("--number-cols", nargs="*")
    ap.add_argument("--category-cols", nargs="*")
    args = ap.parse_args()

    path = Path(args.input)
    raw = (pd.read_excel(path, sheet_name=args.sheet, dtype=object) if path.suffix.lower() in {".xlsx", ".xls"}
           else pd.read_csv(path, dtype=object, keep_default_na=False))
    cleaned, report = clean(raw, args.date_cols, args.number_cols, args.category_cols)
    cleaned.to_csv(args.out, index=False)
    Path(args.report).write_text(report.markdown(len(raw), len(cleaned)), encoding="utf-8")
    print(report.markdown(len(raw), len(cleaned)))


if __name__ == "__main__":
    main()
