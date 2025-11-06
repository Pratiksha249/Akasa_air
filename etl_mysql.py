# etl_mysql.py
# Loads customers (CSV) + orders (XML) into MySQL with idempotent upserts.
# Assumes XML timestamps are in local IST and converts them to UTC for MySQL DATETIME.

import os
import pandas as pd
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# --- Load config from .env ---
load_dotenv()  # make sure .env sits in the same folder as this script

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")

CUSTOMERS_CSV = os.getenv("CUSTOMERS_CSV")
ORDERS_XML    = os.getenv("ORDERS_XML")

if not all([DB_NAME, DB_USER, DB_PASS, CUSTOMERS_CSV, ORDERS_XML]):
    raise RuntimeError("Missing required .env values. Check DB_* and file paths in your .env.")

# --- Create engine (uses PyMySQL driver) ---
engine = create_engine(
    f"mysql+pymysql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}",
    pool_pre_ping=True,
    future=True,
)

# --- Helpers ---
def ist_to_utc_str(ts: str) -> str:
    """
    Convert a naive IST timestamp (e.g., '2025-10-12T09:15:32') to UTC string 'YYYY-MM-DD HH:MM:SS'
    suitable for MySQL DATETIME.
    """
    dt_local = datetime.fromisoformat(ts)  # naive datetime
    if dt_local.tzinfo is None:
        dt_utc = dt_local - timedelta(hours=5, minutes=30)
    else:
        dt_utc = dt_local.astimezone(timezone.utc)
    return dt_utc.replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")

def load_customers(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str).drop_duplicates(subset=["mobile_number"])
    required = {"customer_id", "customer_name", "mobile_number", "region"}
    if not required.issubset(df.columns):
        missing = required - set(df.columns)
        raise ValueError(f"Customers CSV missing columns: {missing}")
    return df

def load_orders(path: str) -> pd.DataFrame:
    tree = ET.parse(path)
    root = tree.getroot()
    rows = [{c.tag: c.text for c in node} for node in root.findall("order")]
    df = pd.DataFrame(rows)

    required = {"order_id", "mobile_number", "order_date_time", "sku_id", "sku_count", "total_amount"}
    if not required.issubset(df.columns):
        missing = required - set(df.columns)
        raise ValueError(f"Orders XML missing fields: {missing}")

    # Cast types
    df["sku_count"]    = df["sku_count"].astype(int)
    df["total_amount"] = df["total_amount"].astype(float)

    # Normalize datetime to UTC string for MySQL DATETIME
    df["order_dt_utc"] = df["order_date_time"].apply(ist_to_utc_str)
    return df

# --- Upserts (idempotent) ---
UPSERT_CUSTOMERS = text("""
    INSERT INTO customers (customer_id, customer_name, mobile_number, region)
    VALUES (:customer_id, :customer_name, :mobile_number, :region)
    ON DUPLICATE KEY UPDATE
        customer_name = VALUES(customer_name),
        mobile_number = VALUES(mobile_number),
        region        = VALUES(region);
""")

UPSERT_ORDERS = text("""
    INSERT INTO orders (order_id, customer_id, order_date_time, total_amount)
    VALUES (:order_id, :customer_id, :order_date_time, :total_amount)
    ON DUPLICATE KEY UPDATE
        customer_id     = VALUES(customer_id),
        order_date_time = VALUES(order_date_time),
        total_amount    = VALUES(total_amount);
""")

UPSERT_ITEMS = text("""
    INSERT INTO order_items (order_id, sku_id, sku_count)
    VALUES (:order_id, :sku_id, :sku_count)
    ON DUPLICATE KEY UPDATE
        sku_count = VALUES(sku_count);
""")

def upsert_customers(conn, df: pd.DataFrame) -> None:
    for _, r in df.iterrows():
        conn.execute(UPSERT_CUSTOMERS, dict(r))

def upsert_orders_and_items(conn, orders_df: pd.DataFrame, customers_df: pd.DataFrame) -> None:
    # Map mobile -> customer_id from customers master
    mobile_to_id = dict(zip(customers_df["mobile_number"], customers_df["customer_id"]))

    # Order headers (one per order_id)
    headers = (
        orders_df[["order_id", "mobile_number", "order_dt_utc", "total_amount"]]
        .drop_duplicates(subset=["order_id"])
        .copy()
    )
    headers["customer_id"] = headers["mobile_number"].map(mobile_to_id)

    # Ensure every order's mobile maps to a known customer
    if headers["customer_id"].isna().any():
        missing = headers[headers["customer_id"].isna()]["mobile_number"].unique().tolist()
        raise RuntimeError(f"Missing customers for mobile(s): {missing}. Load customers first.")

    # Upsert order headers
    for _, r in headers.iterrows():
        conn.execute(UPSERT_ORDERS, {
            "order_id": r["order_id"],
            "customer_id": r["customer_id"],
            "order_date_time": r["order_dt_utc"],
            "total_amount": float(r["total_amount"]),
        })

    # Upsert line items (PK: order_id + sku_id)
    items = orders_df[["order_id", "sku_id", "sku_count"]].drop_duplicates(subset=["order_id", "sku_id"])
    for _, r in items.iterrows():
        conn.execute(UPSERT_ITEMS, {
            "order_id": r["order_id"],
            "sku_id": r["sku_id"],
            "sku_count": int(r["sku_count"]),
        })

def main():
    print("Loading data…")
    customers = load_customers(CUSTOMERS_CSV)
    orders    = load_orders(ORDERS_XML)

    print("Connecting to MySQL…")
    with engine.begin() as conn:  # opens a transaction and commits on exit
        print("Upserting customers…")
        upsert_customers(conn, customers)

        print("Upserting orders & items…")
        upsert_orders_and_items(conn, orders, customers)

    print("Done ✅")

if __name__ == "__main__":
    main()
