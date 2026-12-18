# Power BI model and DAX measures

The pipeline exports a star schema to `outputs/powerbi_tables/`. This page describes how to load it
in Power BI Desktop. (This repo contains the data model and measures, not a `.pbix` file.)

## 1. Load
Get Data -> Text/CSV -> select all six files in `outputs/powerbi_tables/`.
Set `dim_date[date]` as the date table (Mark as date table).

## 2. Relationships (all one-to-many, single direction)
| From (one) | To (many) |
|---|---|
| `dim_model[model_key]` | `fact_claims[model_key]`, `fact_sales[model_key]` |
| `dim_component[component_key]` | `fact_claims[component_key]` |
| `dim_region[region_key]` | `fact_claims[region_key]` |
| `dim_date[date]` | `fact_claims[failure_date]` (active), `fact_claims[sale_date]` (inactive) |
| `dim_date[date]` | `fact_sales[sale_month]` |

## 3. Measures

```DAX
Claims = DISTINCTCOUNT ( fact_claims[claim_id] )

Units Sold = SUM ( fact_sales[units_sold] )

Total Repair Cost = SUM ( fact_claims[repair_cost_egp] )

Avg Repair Cost =
DIVIDE ( [Total Repair Cost], CALCULATE ( COUNTROWS ( fact_claims ), NOT ISBLANK ( fact_claims[repair_cost_egp] ) ) )

-- Claims within 180 days of sale
Early Claims =
CALCULATE ( [Claims], fact_claims[days_to_failure] <= 180 )

-- Early claims per 1,000 units, by sale month cohort (use sale_date relationship)
Early Claims per 1000 =
DIVIDE (
    CALCULATE ( [Early Claims], USERELATIONSHIP ( dim_date[date], fact_claims[sale_date] ) ),
    [Units Sold]
) * 1000

Claims MoM % =
VAR prev = CALCULATE ( [Claims], DATEADD ( dim_date[date], -1, MONTH ) )
RETURN DIVIDE ( [Claims] - prev, prev )

Component Share % =
DIVIDE ( [Claims], CALCULATE ( [Claims], ALL ( dim_component ) ) )

-- Pareto cumulative share (visual sorted by [Claims] descending)
Cumulative Share % =
VAR current = [Claims]
RETURN
DIVIDE (
    SUMX ( FILTER ( ALL ( dim_component[component] ), CALCULATE ( [Claims] ) >= current ), CALCULATE ( [Claims] ) ),
    CALCULATE ( [Claims], ALL ( dim_component ) )
)
```

## 4. Suggested report pages
1. **Overview:** cards for Claims, Early Claims per 1000, Avg Repair Cost; trend by failure month.
2. **Quality watch:** line chart of Early Claims per 1000 by sale month, one line per model; conditional colour for months above the model median x 2.
3. **Root cause:** Pareto by component; matrix of model x component.
4. **Cost:** repair cost by region and status.
