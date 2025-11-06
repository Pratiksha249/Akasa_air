# kpis_pandas.py
# In-memory KPIs from CSV/XML: repeat customers, monthly trends, regional revenue, top spend last 30d.

import os
import pandas as pd
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv

load_dotenv()

CUSTOMERS_CSV = os.getenv("CUSTOMERS_CSV")
ORDERS_XML    = os.getenv("ORDERS_XML")

def ist_to_utc(ts: str) -> datetime:
    dt_local = datetime.fromisoformat(ts)
    if dt_local.tzinfo is None:
        dt_local = dt_local - timedelta(hours=5, minutes=30)
    return dt_local.replace(tzinfo=timezone.utc)

def load_customers(path):
    return pd.read_csv(path, dtype=str).drop_duplicates(subset=["mobile_number"])

def load_orders(path):
    tree = ET.parse(path)
    root = tree.getroot()
    rows = [{c.tag: c.text for c in o} for o in root.findall("order")]
    df = pd.DataFrame(rows)
    df["sku_count"]    = df["sku_count"].astype(int)
    df["total_amount"] = df["total_amount"].astype(float)
    df["order_dt_utc"] = df["order_date_time"].apply(ist_to_utc)
    return df

def main():
    cust = load_customers(CUSTOMERS_CSV)
    orders = load_orders(ORDERS_XML)

    # Build order headers (unique orders)
    headers = (orders[["order_id","mobile_number","order_dt_utc","total_amount"]]
               .drop_duplicates(subset=["order_id"])
               .copy())

    # Join to customers for name/region
    headers = headers.merge(
        cust[["customer_id","customer_name","mobile_number","region"]],
        on="mobile_number",
        how="left"
    )

    # 1) Repeat Customers
    repeat = (headers.groupby(["customer_id","customer_name"], dropna=False)
                     .agg(order_count=("order_id","nunique"))
                     .reset_index()
                     .query("order_count > 1")
                     .sort_values(["order_count","customer_id"], ascending=[False, True]))

    # 2) Monthly Order Trends (robust)
    headers["year"]  = headers["order_dt_utc"].dt.year
    headers["month"] = headers["order_dt_utc"].dt.month
    headers["year_month"] = headers["year"].astype(str) + "-" + headers["month"].astype(str).str.zfill(2)
    trend = (headers.groupby(["year","month","year_month"])
                    .agg(orders_count=("order_id","nunique"))
                    .reset_index()
                    .sort_values(["year","month"])[["year_month","orders_count"]])

    # 3) Regional Revenue
    regional = (headers.groupby("region", dropna=False)
                       .agg(revenue=("total_amount","sum"))
                       .reset_index()
                       .sort_values(["revenue","region"], ascending=[False, True]))

    # 4) Top Customers by Spend (Last 30 Days)
    now_utc = datetime.now(timezone.utc)
    recent = headers[headers["order_dt_utc"] >= (now_utc - timedelta(days=30))]
    top_30d = (recent.groupby(["customer_id","customer_name","region"], dropna=False)
                     .agg(spend_30d=("total_amount","sum"))
                     .reset_index()
                     .sort_values(["spend_30d","customer_id"], ascending=[False, True]))

    # Print
    with pd.option_context("display.max_rows", 200, "display.width", 120):
        print("\n== Repeat Customers (>1 order) ==")
        print(repeat if not repeat.empty else "None")

        print("\n== Monthly Order Trends ==")
        print(trend)

        print("\n== Regional Revenue ==")
        print(regional)

        print("\n== Top Customers (Last 30 Days) ==")
        print(top_30d if not top_30d.empty else "None")

    # Save CSVs (optional deliverables)
    repeat.to_csv("kpi_repeat_customers.csv", index=False)
    trend.to_csv("kpi_monthly_trend.csv", index=False)
    regional.to_csv("kpi_regional_revenue.csv", index=False)
    top_30d.to_csv("kpi_top_customers_30d.csv", index=False)

if __name__ == "__main__":
    main()
