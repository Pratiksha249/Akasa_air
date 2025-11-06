# AkasaAir — Data Engineering Task

## Overview
This project ingests **customers (CSV)** and **orders (XML)** into **MySQL**, performs idempotent upserts, normalizes timestamps to **UTC**, and computes four KPIs:
1. Repeat Customers  
2. Monthly Order Trends  
3. Regional Revenue  
4. Top Customers in the Last 30 Days

Two ways to compute KPIs:
- **Table-based (SQL)** — using MySQL
- **In-memory (Pandas)** — using Python

## Tech Stack
- Python (pandas, SQLAlchemy, PyMySQL, python-dotenv)
- MySQL (Workbench / Server 8.0)
- CSV + XML parsing

## Project Structure
AkasaAir-DE-Project/
├─ etl_mysql.py # ETL: CSV+XML -> MySQL (upserts, UTC normalization)
├─ kpis_pandas.py # In-memory KPIs (optional)
├─ kpis_sql.sql # Four KPI queries (SQL)
├─ schema_mysql.sql # DDL: customers, orders, order_items
├─ requirements.txt
├─ .env.example # sample env, copy to .env and fill
├─ .gitignore
├─ data/
│ ├─ task_DE_new_customers.csv
│ └─ task_DE_new_orders.xml
└─ docs/
└─ ERD.png (optional)

## Design & Assumptions
- **Relational schema** separates orders and order items; orders link to customers via `customer_id`.
- **Idempotency**: ETL uses `INSERT ... ON DUPLICATE KEY UPDATE` to support re-runs safely.
- **Deduplication**: Customers are deduped by `mobile_number`; `order_items` primary key = `(order_id, sku_id)`.
- **Time zone**: XML timestamps are naive local time (IST). ETL converts to **UTC** before storing in MySQL `DATETIME`.
- **Validation**: Basic type casts and column presence checks.
- **Security**: Credentials are read from `.env` (not committed). Parameterized SQL via SQLAlchemy.

## How to Run

### 0) Prereqs
- Python 3.10+
- MySQL Server 8.0
- MySQL Workbench (or CLI)

### 1) Create database & tables
Open MySQL Workbench → new SQL tab → run:
sql
SOURCE /full/path/to/schema_mysql.sql;
(or copy-paste contents of schema_mysql.sql and execute.)

2) Configure environment

Copy .env.example → .env and update values:
DB_HOST=localhost
DB_PORT=3308     # or 3306
DB_NAME=akasa_air_db
DB_USER=akasa_user
DB_PASS=StrongPass!123
CUSTOMERS_CSV=./data/task_DE_new_customers.csv
ORDERS_XML=./data/task_DE_new_orders.xml

3) Install Python deps
pip install -r requirements.txt

4) Run ETL (loads MySQL)
python etl_mysql.py

Expected:
Loading data…
Connecting to MySQL…
Upserting customers…
Upserting orders & items…
Done ✅

5) KPIs (choose one)

A) SQL in Workbench

Open kpis_sql.sql → Execute all.

Export each result grid as CSV (toolbar → Export).

B) In-memory Pandas
python kpis_pandas.py

This prints KPIs and writes CSVs:
kpi_repeat_customers.csv
kpi_monthly_trend.csv
kpi_regional_revenue.csv
kpi_top_customers_30d.csv
