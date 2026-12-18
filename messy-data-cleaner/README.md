# messy-data-cleaner (sample project)

A small command-line tool that cleans a messy CSV/Excel table **and writes a report explaining every change**,
including the cells it could not understand. The goal is a cleaner you can trust: it never silently guesses.

> The sample file `sample/messy_customers.csv` is synthetic (fictional names and numbers).
> This is a personal sample project, not client work.

## Before and after
| Raw value | Cleaned |
|---|---|
| `EGP 1,200.50`, `1,250`, `1.250,50`, `(300)` | `1200.5`, `1250`, `1250.5`, `-300` |
| `06/01/2025`, `13/01/2025`, `15 Jan 2025`, `Jan 18, 2025` | one consistent date column (day-first is learned from `13/01`) |
| `Cairo`, `cairo `, `Cario`, `Cairoo` | `Cairo` |
| `N/A`, `-`, `null` | blank |
| `1,10O` (letter O instead of zero) | blank + listed under "Needs a human look" |
| exact duplicate row | removed and counted |
| same person, different `customer_id` | **kept** and flagged as a possible duplicate |

Output of the sample run (`sample/cleaning_report.md`):

```
Rows in: 13   Rows out: 12
- Parsed `signup_date` as dates: 12 of 13 values.
- Merged near-duplicate labels in `region`: `Cario`->`Cairo`, `Cairoo`->`Cairo`
- Removed 1 exact duplicate rows.
Needs a human look
- `signup_date`: 1 values could not be read as dates, e.g. ['not a date']
- `total_revenue`: 1 values were not numbers and were left blank.
- 2 rows are identical except for `customer_id` (possible duplicate records); kept.
```

## Design choices
- **No silent guessing.** A value that is not clearly a number or date becomes blank and is reported. A stray letter
  inside a number is never dropped (`1,10O` is not turned into `1.1`).
- **One date convention per column.** Day-first or month-first is decided from the whole column (a value like `13/01`
  proves day-first). If it cannot be decided, the report says so.
- **Safe label merging.** A spelling is merged only if it is similar to a much more common one, so real categories
  such as `Active` and `Inactive` are never combined.
- **Auditable.** Every step has counts, and the original file is never modified.

## Use it
```bash
pip install pandas openpyxl pytest
python cleaner.py sample/messy_customers.csv --out cleaned.csv --report cleaning_report.md
python cleaner.py data.xlsx --sheet Sheet1 --date-cols signup_date --number-cols revenue --category-cols region
pytest -q
```
Columns are detected from their names (date, amount, region...). Use `--date-cols`, `--number-cols` and
`--category-cols` to choose them yourself.

## Limits
- Label merging uses string similarity, which fits typos but not synonyms (`Alex` vs `Alexandria`).
- Only one convention for decimals and thousands is resolved per value, not per column.
