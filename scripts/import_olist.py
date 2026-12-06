"""Import Olist CSVs directly into the existing MySQL schema."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
import pymysql
from dotenv import load_dotenv
from pymysql.cursors import DictCursor

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_SOURCE = PROJECT_ROOT / "data" / "raw" / "olist"
if not DEFAULT_SOURCE.is_dir():
    DEFAULT_SOURCE = PROJECT_ROOT / "data" / "raw"
DEFAULT_DATABASE = "ecommerce_support"
DEFAULT_REPORT = PROJECT_ROOT / "evaluation" / "olist_import_report.json"

STATUS_ZH = {
    "created": "已创建",
    "approved": "已付款",
    "invoiced": "已开票",
    "processing": "处理中",
    "shipped": "运输中",
    "delivered": "已签收",
    "unavailable": "商品缺货",
    "canceled": "已取消",
}

REQUIRED_FILES = {
    "customers": "olist_customers_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "translations": "product_category_name_translation.csv",
}


def _phone_last4(customer_unique_id: str) -> str:
    """Create a stable demo credential from an already-anonymized customer id."""
    digest = hashlib.sha256(customer_unique_id.encode()).hexdigest()
    return f"{int(digest[:8], 16) % 10000:04d}"


def _read_csvs(source: Path) -> dict[str, pd.DataFrame]:
    missing = [filename for filename in REQUIRED_FILES.values() if not (source / filename).exists()]
    if missing:
        raise FileNotFoundError(f"缺少Olist文件：{', '.join(missing)}")
    return {
        name: pd.read_csv(source / filename, low_memory=False)
        for name, filename in REQUIRED_FILES.items()
    }


def _prepare_frames(
    frames: dict[str, pd.DataFrame],
    limit: int | None,
) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    orders = frames["orders"].copy()
    orders = orders.sort_values(["order_purchase_timestamp", "order_id"]).reset_index(drop=True)
    if limit is not None:
        orders = orders.head(limit).copy()

    orders["order_alias"] = [f"OL{index:06d}" for index in range(1, len(orders) + 1)]
    order_aliases = orders[["order_id", "order_alias"]].copy()
    selected_order_ids = set(orders["order_id"])

    purchase_dates = pd.to_datetime(orders["order_purchase_timestamp"], errors="coerce")
    delivered_dates = pd.to_datetime(orders["order_delivered_customer_date"], errors="coerce")
    estimated_dates = pd.to_datetime(orders["order_estimated_delivery_date"], errors="coerce")
    snapshot_date = purchase_dates.max()
    if pd.isna(snapshot_date):
        raise ValueError("订单数据没有有效的购买时间")

    days_since_delivery = (snapshot_date - delivered_dates).dt.days
    orders["days_since_delivery"] = days_since_delivery.where(days_since_delivery >= 0).astype(
        "Int64"
    )
    delivery_delay_days = (delivered_dates - estimated_dates).dt.days
    orders["delivery_delay_days"] = delivery_delay_days.astype("Int64")
    undelivered_late = (
        delivered_dates.isna()
        & estimated_dates.notna()
        & (estimated_dates < snapshot_date)
        & ~orders["order_status"].isin(["canceled", "unavailable"])
    )
    orders["is_delivery_late"] = ((delivery_delay_days > 0) | undelivered_late).astype(int)
    orders["status_zh"] = orders["order_status"].map(STATUS_ZH).fillna(orders["order_status"])
    orders = orders.rename(columns={"order_id": "source_order_id"})
    orders = orders[
        [
            "order_alias",
            "source_order_id",
            "customer_id",
            "order_status",
            "status_zh",
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
            "days_since_delivery",
            "delivery_delay_days",
            "is_delivery_late",
        ]
    ]

    customer_ids = set(orders["customer_id"])
    customers = frames["customers"][frames["customers"]["customer_id"].isin(customer_ids)].copy()
    customers["demo_phone_last4"] = customers["customer_unique_id"].map(_phone_last4)

    items = frames["items"][frames["items"]["order_id"].isin(selected_order_ids)].merge(
        order_aliases, on="order_id", how="inner"
    )
    items = items.drop(columns=["order_id"])
    product_ids = set(items["product_id"].dropna())
    seller_ids = set(items["seller_id"].dropna())

    products = frames["products"][frames["products"]["product_id"].isin(product_ids)].copy()
    products = products.merge(
        frames["translations"],
        on="product_category_name",
        how="left",
    )

    sellers = frames["sellers"][frames["sellers"]["seller_id"].isin(seller_ids)].copy()

    payments = frames["payments"][frames["payments"]["order_id"].isin(selected_order_ids)].merge(
        order_aliases, on="order_id", how="inner"
    )
    payments = payments.drop(columns=["order_id"])

    reviews = frames["reviews"][frames["reviews"]["order_id"].isin(selected_order_ids)].merge(
        order_aliases, on="order_id", how="inner"
    )
    reviews = reviews.drop(columns=["order_id"]).reset_index(drop=True)
    reviews.insert(0, "review_row_id", range(1, len(reviews) + 1))

    prepared = {
        "olist_customers": customers,
        "olist_orders": orders,
        "olist_order_items": items,
        "olist_products": products,
        "olist_sellers": sellers,
        "olist_order_payments": payments,
        "olist_order_reviews": reviews,
    }
    metadata = {
        "source": "Brazilian E-Commerce Public Dataset by Olist",
        "license": "CC BY-NC-SA 4.0",
        "snapshot_date": snapshot_date.isoformat(),
        "order_count": len(orders),
        "generated_phone_note": (
            "demo_phone_last4 is deterministically derived from anonymized "
            "customer_unique_id; it is not a real phone number"
        ),
    }
    return prepared, metadata


# Insert parents before children; delete in the reverse order without disabling FKs.
MYSQL_IMPORT_TABLES = (
    "olist_customers",
    "olist_products",
    "olist_sellers",
    "olist_orders",
    "olist_order_items",
    "olist_order_payments",
    "olist_order_reviews",
)
CSV_IMPORT_NAME = "olist_csv_direct_v1"


def _source_fingerprint(source: Path, limit: int | None) -> str:
    digest = hashlib.sha256()
    digest.update(json.dumps({"version": CSV_IMPORT_NAME, "limit": limit}).encode())
    for filename in sorted(REQUIRED_FILES.values()):
        digest.update(filename.encode())
        with (source / filename).open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
    return digest.hexdigest()


def _mysql_value(value: Any) -> Any:
    """PyMySQL cannot encode NaN/pd.NA; unwrap NumPy scalars as well."""
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    return value.item() if hasattr(value, "item") else value


def _mysql_counts(connection: pymysql.Connection) -> dict[str, int]:
    with connection.cursor() as cursor:
        counts = {}
        for table in MYSQL_IMPORT_TABLES:
            cursor.execute(f"SELECT COUNT(*) AS count FROM `{table}`")
            counts[table] = int(cursor.fetchone()["count"])
        return counts


def _validate_mysql_schema(
    connection: pymysql.Connection,
    database: str,
    prepared: dict[str, pd.DataFrame],
) -> None:
    """Require existing transactional tables; never create or replace schemas."""
    required = set(MYSQL_IMPORT_TABLES) | {
        "dataset_metadata",
        "migration_history",
        "olist_support_tickets",
    }
    if set(prepared) != set(MYSQL_IMPORT_TABLES):
        raise ValueError("导入数据表集合与预期不一致")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT TABLE_NAME AS table_name, ENGINE AS engine "
            "FROM information_schema.tables WHERE table_schema = %s",
            (database,),
        )
        tables = {row["table_name"]: row["engine"] for row in cursor.fetchall()}
        missing = required - tables.keys()
        if missing:
            raise ValueError(f"数据库缺少表：{', '.join(sorted(missing))}")
        for table in required:
            if str(tables[table]).lower() != "innodb":
                raise ValueError(f"{table} 必须使用 InnoDB，才能保证导入失败回滚")
        for table, frame in prepared.items():
            # Table identifiers come exclusively from the constant allowlist.
            cursor.execute(f"SHOW COLUMNS FROM `{table}`")
            columns = {row["Field"] for row in cursor.fetchall()}
            unknown = set(frame.columns) - columns
            if unknown:
                raise ValueError(f"{table} 缺少字段：{', '.join(sorted(unknown))}")


def _mysql_quality_report(connection: pymysql.Connection) -> dict[str, Any]:
    counts = _mysql_counts(connection)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS count FROM olist_order_items AS i "
            "LEFT JOIN olist_orders AS o ON o.order_alias = i.order_alias "
            "WHERE o.order_alias IS NULL"
        )
        orphan_items = int(cursor.fetchone()["count"])
        cursor.execute(
            "SELECT COUNT(*) AS count FROM ("
            "SELECT order_alias FROM olist_orders GROUP BY order_alias "
            "HAVING COUNT(*) > 1) AS duplicates"
        )
        duplicate_aliases = int(cursor.fetchone()["count"])
        cursor.execute(
            "SELECT o.order_alias, c.demo_phone_last4, o.status_zh, "
            "COALESCE(p.product_category_name_english, p.product_category_name) AS category "
            "FROM olist_orders AS o "
            "JOIN olist_customers AS c ON c.customer_id = o.customer_id "
            "LEFT JOIN olist_order_items AS i ON i.order_alias = o.order_alias "
            "LEFT JOIN olist_products AS p ON p.product_id = i.product_id "
            "WHERE o.order_status IN ('delivered', 'shipped') "
            "ORDER BY o.order_purchase_timestamp DESC LIMIT 5"
        )
        demo_orders = [
            (row["order_alias"], row["demo_phone_last4"], row["status_zh"], row["category"])
            for row in cursor.fetchall()
        ]
    return {
        "counts": counts,
        "orphan_items": orphan_items,
        "duplicate_aliases": duplicate_aliases,
        "demo_orders": demo_orders,
    }


def _write_mysql_database(
    connection: pymysql.Connection,
    database: str,
    prepared: dict[str, pd.DataFrame],
    metadata: dict[str, Any],
    fingerprint: str,
    *,
    batch_size: int = 2000,
    force: bool = False,
) -> dict[str, Any]:
    """Import all frames in one transaction; a batch is not a commit boundary."""
    if batch_size <= 0:
        raise ValueError("batch_size 必须大于 0")
    _validate_mysql_schema(connection, database, prepared)
    lock_name = "olist_csv:" + hashlib.sha256(database.encode()).hexdigest()[:40]
    with connection.cursor() as cursor:
        cursor.execute("SELECT GET_LOCK(%s, 0) AS acquired", (lock_name,))
        if cursor.fetchone()["acquired"] != 1:
            raise RuntimeError("已有 CSV 导入任务正在运行，请稍后重试")
    try:
        connection.begin()
        expected = {table: len(prepared[table]) for table in MYSQL_IMPORT_TABLES}
        counts = _mysql_counts(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT source_sha256 FROM migration_history WHERE migration_name = %s",
                (CSV_IMPORT_NAME,),
            )
            previous = cursor.fetchone()
            if (
                previous
                and previous["source_sha256"] == fingerprint
                and counts == expected
                and not force
            ):
                report = _mysql_quality_report(connection)
                if report["orphan_items"] or report["duplicate_aliases"]:
                    raise RuntimeError("现有数据未通过质量检查")
                connection.rollback()
                return {**report, "skipped": True}
            if any(counts.values()):
                if not force:
                    raise FileExistsError(
                        "目标 Olist 表已有数据。需要替换时使用 --force；已有客服工单不会被删除。"
                    )
                cursor.execute("SELECT COUNT(*) AS count FROM olist_support_tickets")
                if cursor.fetchone()["count"]:
                    raise RuntimeError(
                        "已有 Olist 客服工单，拒绝替换其关联订单；请先备份并单独处理工单关联。"
                    )
                for table in reversed(MYSQL_IMPORT_TABLES):
                    cursor.execute(f"DELETE FROM `{table}`")

            for table in MYSQL_IMPORT_TABLES:
                frame = prepared[table]
                columns = ", ".join(f"`{column}`" for column in frame.columns)
                placeholders = ", ".join(["%s"] * len(frame.columns))
                statement = f"INSERT INTO `{table}` ({columns}) VALUES ({placeholders})"
                for start in range(0, len(frame), batch_size):
                    batch = [
                        tuple(_mysql_value(value) for value in row)
                        for row in frame.iloc[start : start + batch_size].itertuples(
                            index=False, name=None
                        )
                    ]
                    cursor.executemany(statement, batch)
                print(f"  {table}: {len(frame):,} 行", flush=True)
            # Preserve metadata belonging to other importers.
            cursor.executemany(
                "INSERT INTO dataset_metadata (`key`, value) VALUES (%s, %s) "
                "ON DUPLICATE KEY UPDATE value = VALUES(value)",
                [(key, json.dumps(value, ensure_ascii=False)) for key, value in metadata.items()],
            )
            report = _mysql_quality_report(connection)
            if (
                report["counts"] != expected
                or report["orphan_items"]
                or report["duplicate_aliases"]
            ):
                raise RuntimeError("导入行数或关联质量校验失败，本次导入已回滚")
            cursor.execute(
                "INSERT INTO migration_history (migration_name, source_sha256) VALUES (%s, %s) "
                "ON DUPLICATE KEY UPDATE source_sha256 = VALUES(source_sha256), "
                "completed_at = CURRENT_TIMESTAMP",
                (CSV_IMPORT_NAME, fingerprint),
            )
        connection.commit()
        return {**report, "skipped": False}
    except Exception:
        connection.rollback()
        raise
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT RELEASE_LOCK(%s)", (lock_name,))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    # Do not import core.settings: importing CSVs needs no LLM API key.
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument(
        "--database",
        default=os.getenv("MYSQL_DATABASE", DEFAULT_DATABASE),
        help="目标 MySQL 数据库名称",
    )
    parser.add_argument("--host", default=os.getenv("MYSQL_HOST", "127.0.0.1"))
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("MYSQL_PORT", "3306")),
    )
    parser.add_argument("--user", default=os.getenv("MYSQL_USER", "support_app"))
    parser.add_argument("--batch-size", type=int, default=2000)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--force", action="store_true", help="允许替换已有数据；不删除客服工单")
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit <= 0:
        parser.error("--limit 必须大于 0")
    if args.batch_size <= 0:
        parser.error("--batch-size 必须大于 0")
    if not 1 <= args.port <= 65535:
        parser.error("--port 必须在 1 到 65535 之间")
    return args


def main() -> None:
    args = parse_args()
    source = args.source.resolve()

    fingerprint = _source_fingerprint(source, args.limit)
    frames = _read_csvs(source)
    prepared, metadata = _prepare_frames(frames, args.limit)
    # Refuse a moving source instead of recording a fingerprint for different bytes.
    if _source_fingerprint(source, args.limit) != fingerprint:
        raise RuntimeError("读取过程中 CSV 文件发生变化，请重试")
    database = args.database
    print(f"CSV 文件内容导入 MySQL 数据库：{database}…", flush=True)
    with pymysql.connect(
        host=args.host,
        port=args.port,
        user=args.user,
        password=os.getenv("MYSQL_PASSWORD", "support_dev_password"),
        database=database,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=15,
    ) as connection:
        report = _write_mysql_database(
            connection,
            database,
            prepared,
            metadata,
            fingerprint,
            batch_size=args.batch_size,
            force=args.force,
        )
    report["database"] = database
    report.update(backend="mysql", metadata=metadata)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    result = "数据已存在，跳过写入" if report["skipped"] else "导入完成"
    print(f"导入报告已保存至：{args.report.resolve()}", flush=True)


if __name__ == "__main__":
    main()
