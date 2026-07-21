---
name: data-analysis
description: Use this skill when the user uploads Excel (.xlsx/.xls) or CSV files and wants to perform data analysis, generate statistics, create summaries, pivot tables, SQL queries, or any form of structured data exploration. Supports multi-sheet Excel workbooks, aggregation, filtering, joins, and exporting results to CSV/JSON/Markdown.
---

# Data Analysis Skill

## Overview

Analyze user-uploaded CSV/Excel files using DuckDB (SQL) or pandas via the `execute_python` tool. All code runs in the session workspace — use **relative filenames only** (e.g. `"data.csv"`, not `"/data.csv"`).

## Workflow

> **Always call `profile_file(filename)` before writing any query or analysis code.**
> Read the JSON output carefully — use `format`, `header_row`, `subtotal_rows`, and `search_hint` to write correct code.

### Step 1: Discover files

Use `ls /` to list uploaded files in the workspace.

### Step 2: Profile structure

```python
# profile_file returns JSON — parse it to guide your analysis:
# {
#   "format": "normal" | "eav" | "multi-table",
#   "header_row": 0,          # 0-indexed
#   "subtotal_rows": [12, 45], # exclude from aggregation
#   "columns": [{"name": "...", "dtype": "string|integer|float|datetime", ...}],
#   "search_hint": "..."       # EAV search pattern
# }
```

**If `format` == `"normal"`**: use `header_row` as skiprows:
```python
import pandas as pd
df = pd.read_csv('filename.csv', skiprows=header_row, header=0)
# Or with DuckDB (auto-detects header):
import duckdb
con = duckdb.connect()
con.execute("CREATE TABLE t AS SELECT * FROM read_csv_auto('filename.csv')")
print(con.execute("SELECT * FROM t LIMIT 5").fetchdf().to_string())
```

**If `format` == `"eav"`**: read with `header=None`, use `search_hint`:
```python
import pandas as pd
df = pd.read_csv('filename.csv', header=None, dtype=str)
# Use search_hint from profile — e.g.:
results = df[(df[1]=='ho_ten') & (df[2].astype(str).str.contains('keyword', case=False, na=False))]
print(results.to_string())
```

### Step 3: Search across all columns (normal format)

```python
import pandas as pd
df = pd.read_csv('filename.csv')
mask = df.apply(lambda c: c.astype(str).str.contains('keyword', case=False, na=False)).any(axis=1)
print(df[mask].to_string())
```

### Step 4: SQL queries via DuckDB

```python
import duckdb
con = duckdb.connect()
con.execute("CREATE TABLE t AS SELECT * FROM read_csv_auto('filename.csv')")
result = con.execute("""
    SELECT category, COUNT(*) as cnt, AVG(amount) as avg_amount
    FROM t
    GROUP BY category ORDER BY cnt DESC
""").fetchdf()
print(result.to_string())
```

## Analysis Patterns

### Basic exploration
```sql
SELECT COUNT(*) FROM t;
SELECT DISTINCT category FROM t;
SELECT category, COUNT(*) as cnt FROM t GROUP BY category ORDER BY cnt DESC;
SELECT MIN(date_col), MAX(date_col) FROM t;
```

### Aggregation
```sql
SELECT category, DATE_TRUNC('month', order_date) as month, SUM(revenue) as total
FROM t GROUP BY category, month ORDER BY month;
```

### Window functions
```sql
SELECT order_date, amount,
       SUM(amount) OVER (ORDER BY order_date) as running_total,
       RANK() OVER (ORDER BY amount DESC) as rnk
FROM t;
```

### Statistical summary
```python
import duckdb
con = duckdb.connect()
con.execute("CREATE TABLE t AS SELECT * FROM read_csv_auto('filename.csv')")
# Numeric cols
print(con.execute("""
    SELECT COUNT(*) as cnt, AVG(col) as mean, STDDEV(col) as std,
           MIN(col), MEDIAN(col), MAX(col)
    FROM t
""").fetchdf().to_string())
```

Or use pandas:
```python
import pandas as pd
df = pd.read_csv('filename.csv')
print(df.describe(include='all').to_string())
```

### Cross-file join
```python
import duckdb
con = duckdb.connect()
con.execute("CREATE TABLE orders AS SELECT * FROM read_csv_auto('orders.csv')")
con.execute("CREATE TABLE customers AS SELECT * FROM read_csv_auto('customers.csv')")
result = con.execute("""
    SELECT c.region, AVG(o.amount) as avg_order
    FROM orders o JOIN customers c ON o.customer_id = c.id
    GROUP BY c.region ORDER BY avg_order DESC
""").fetchdf()
print(result.to_string())
```

### Export results
```python
result_df = con.execute("SELECT * FROM t WHERE amount > 1000").fetchdf()
result_df.to_csv('output.csv', index=False)
print(f"Exported {len(result_df)} rows to output.csv")
```

## Table naming (DuckDB)

- CSV: filename without extension becomes table name (`data.csv` → `data`)
- Excel: each sheet name becomes a table name
- Names with spaces/special chars: auto-sanitize or quote with double quotes (`"Sheet Name"`)

## Notes

- Always print results — the agent sees only stdout
- For large files, DuckDB handles them efficiently without loading into memory
- Column names with spaces: use double quotes in SQL (`"Column Name"`)
- `read_csv_auto` detects types and headers automatically; use `header=False` or `skip=N` for non-standard files
