# Cleaning report

- Rows in: **13**
- Rows out: **12**

## Steps
- Renamed 6 columns to snake_case: `Customer ID`->`customer_id`, `Customer Name`->`customer_name`, `Signup Date`->`signup_date`, `Region`->`region`, `Total Revenue`->`total_revenue`, `Status`->`status`
- Trimmed whitespace in 6 text columns and set 3 placeholder values (N/A, -, null...) to blank.
- Parsed `signup_date` as dates: 12 of 13 values.
- Parsed `total_revenue` as numbers: 9 of 10 values.
- Merged near-duplicate labels in `region`: `Cario`->`Cairo`, `Cairoo`->`Cairo`
- Removed 1 exact duplicate rows.

## Needs a human look
- `signup_date`: 1 values could not be read as dates, e.g. ['not a date']
- `total_revenue`: 1 values were not numbers and were left blank.
- 2 rows are identical except for `customer_id` (possible duplicate records, e.g. ids ['1001', '1007']); kept.
- `total_revenue`: 4 of 12 values are blank (33%).
