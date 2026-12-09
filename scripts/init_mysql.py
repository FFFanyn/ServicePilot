"""Initialize local MySQL business tables and demo rows without replacing existing data."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import pymysql
from dotenv import load_dotenv
from pymysql.cursors import DictCursor

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def schema_statements() -> list[str]:
    return [
        """
        CREATE TABLE IF NOT EXISTS agent_runs (
            run_id CHAR(36) NOT NULL PRIMARY KEY,
            thread_id VARCHAR(255) NOT NULL,
            agent_id VARCHAR(100) NOT NULL,
            status VARCHAR(20) NOT NULL,
            started_at DATETIME(6) NOT NULL,
            finished_at DATETIME(6) NULL,
            error_type VARCHAR(100) NULL,
            INDEX idx_agent_runs_thread (thread_id),
            INDEX idx_agent_runs_started_at (started_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS agent_run_events (
            event_id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
            run_id CHAR(36) NOT NULL,
            event_type VARCHAR(50) NOT NULL,
            intent VARCHAR(50) NULL,
            tool_name VARCHAR(100) NULL,
            reason VARCHAR(255) NULL,
            status VARCHAR(20) NULL,
            duration_ms DECIMAL(12, 2) NULL,
            error_type VARCHAR(100) NULL,
            created_at DATETIME(6) NOT NULL,
            outcome VARCHAR(32) NULL,
            INDEX idx_agent_run_events_run (run_id, event_id),
            CONSTRAINT fk_agent_run_events_run FOREIGN KEY (run_id) REFERENCES agent_runs(run_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS customers (
            id VARCHAR(32) PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            phone_last4 CHAR(4) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS orders (
            id VARCHAR(32) PRIMARY KEY,
            customer_id VARCHAR(32) NOT NULL,
            status VARCHAR(32) NOT NULL,
            product_name VARCHAR(255) NOT NULL,
            delivered_days_ago INTEGER NULL,
            item_condition VARCHAR(32) NOT NULL,
            CONSTRAINT fk_orders_customer
                FOREIGN KEY (customer_id) REFERENCES customers(id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS support_tickets (
            id VARCHAR(32) PRIMARY KEY,
            order_id VARCHAR(32) NOT NULL,
            category VARCHAR(100) NOT NULL,
            summary TEXT NOT NULL,
            status VARCHAR(32) NOT NULL,
            idempotency_key VARCHAR(255) NOT NULL UNIQUE,
            created_at VARCHAR(40) NOT NULL,
            INDEX idx_support_tickets_order (order_id),
            CONSTRAINT fk_support_ticket_order
                FOREIGN KEY (order_id) REFERENCES orders(id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS olist_customers (
            customer_id VARCHAR(64) PRIMARY KEY,
            customer_unique_id VARCHAR(64) NOT NULL,
            customer_zip_code_prefix INTEGER NULL,
            customer_city VARCHAR(100) NULL,
            customer_state VARCHAR(8) NULL,
            demo_phone_last4 CHAR(4) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS olist_orders (
            order_alias VARCHAR(16) PRIMARY KEY,
            source_order_id VARCHAR(64) NOT NULL UNIQUE,
            customer_id VARCHAR(64) NOT NULL,
            order_status VARCHAR(32) NOT NULL,
            status_zh VARCHAR(32) NOT NULL,
            order_purchase_timestamp VARCHAR(32) NULL,
            order_approved_at VARCHAR(32) NULL,
            order_delivered_carrier_date VARCHAR(32) NULL,
            order_delivered_customer_date VARCHAR(32) NULL,
            order_estimated_delivery_date VARCHAR(32) NULL,
            days_since_delivery INTEGER NULL,
            delivery_delay_days INTEGER NULL,
            is_delivery_late TINYINT NOT NULL,
            INDEX idx_olist_orders_customer (customer_id),
            INDEX idx_olist_orders_status (order_status),
            INDEX idx_olist_orders_late (is_delivery_late),
            CONSTRAINT fk_olist_orders_customer
                FOREIGN KEY (customer_id) REFERENCES olist_customers(customer_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS olist_products (
            product_id VARCHAR(64) PRIMARY KEY,
            product_category_name VARCHAR(100) NULL,
            product_name_lenght DOUBLE NULL,
            product_description_lenght DOUBLE NULL,
            product_photos_qty DOUBLE NULL,
            product_weight_g DOUBLE NULL,
            product_length_cm DOUBLE NULL,
            product_height_cm DOUBLE NULL,
            product_width_cm DOUBLE NULL,
            product_category_name_english VARCHAR(100) NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS olist_sellers (
            seller_id VARCHAR(64) PRIMARY KEY,
            seller_zip_code_prefix INTEGER NULL,
            seller_city VARCHAR(100) NULL,
            seller_state VARCHAR(8) NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS olist_order_items (
            order_item_id INTEGER NOT NULL,
            product_id VARCHAR(64) NULL,
            seller_id VARCHAR(64) NULL,
            shipping_limit_date VARCHAR(32) NULL,
            price DOUBLE NULL,
            freight_value DOUBLE NULL,
            order_alias VARCHAR(16) NOT NULL,
            PRIMARY KEY (order_alias, order_item_id),
            INDEX idx_olist_items_product (product_id),
            INDEX idx_olist_items_seller (seller_id),
            CONSTRAINT fk_olist_items_order
                FOREIGN KEY (order_alias) REFERENCES olist_orders(order_alias),
            CONSTRAINT fk_olist_items_product
                FOREIGN KEY (product_id) REFERENCES olist_products(product_id),
            CONSTRAINT fk_olist_items_seller
                FOREIGN KEY (seller_id) REFERENCES olist_sellers(seller_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS olist_order_payments (
            payment_sequential INTEGER NOT NULL,
            payment_type VARCHAR(32) NULL,
            payment_installments INTEGER NULL,
            payment_value DOUBLE NULL,
            order_alias VARCHAR(16) NOT NULL,
            PRIMARY KEY (order_alias, payment_sequential),
            INDEX idx_olist_payments_order (order_alias),
            CONSTRAINT fk_olist_payments_order
                FOREIGN KEY (order_alias) REFERENCES olist_orders(order_alias)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS olist_order_reviews (
            review_row_id INTEGER PRIMARY KEY,
            review_id VARCHAR(64) NULL,
            review_score INTEGER NULL,
            review_comment_title TEXT NULL,
            review_comment_message TEXT NULL,
            review_creation_date VARCHAR(32) NULL,
            review_answer_timestamp VARCHAR(32) NULL,
            order_alias VARCHAR(16) NOT NULL,
            INDEX idx_olist_reviews_order (order_alias),
            CONSTRAINT fk_olist_reviews_order
                FOREIGN KEY (order_alias) REFERENCES olist_orders(order_alias)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS olist_support_tickets (
            id VARCHAR(32) PRIMARY KEY,
            order_alias VARCHAR(16) NOT NULL,
            category VARCHAR(100) NOT NULL,
            summary TEXT NOT NULL,
            status VARCHAR(32) NOT NULL,
            idempotency_key VARCHAR(255) NOT NULL UNIQUE,
            created_at VARCHAR(40) NOT NULL,
            INDEX idx_olist_tickets_order (order_alias),
            CONSTRAINT fk_olist_ticket_order
                FOREIGN KEY (order_alias) REFERENCES olist_orders(order_alias)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        # PendingAction建表
        """
        CREATE TABLE IF NOT EXISTS pending_actions (
            id CHAR(36) PRIMARY KEY,

            thread_id VARCHAR(128) NOT NULL,
            user_id VARCHAR(128) NOT NULL,
            interrupt_id VARCHAR(128) NULL,

            tool_name VARCHAR(100) NOT NULL,
            arguments_json JSON NOT NULL,

            status VARCHAR(24) NOT NULL,
            expires_at DATETIME(6) NOT NULL,

            result_json JSON NULL,

            created_at DATETIME(6) NOT NULL,
            updated_at DATETIME(6) NOT NULL,

            INDEX idx_pending_actions_thread_status (thread_id, status),
            UNIQUE KEY uq_pending_thread_interrupt (thread_id, interrupt_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS consumed_approval_tokens (
            jti VARCHAR(64) PRIMARY KEY,
            action_id CHAR(36) NOT NULL,
            expires_at DATETIME(6) NOT NULL,
            consumed_at DATETIME(6) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS dataset_metadata (
            `key` VARCHAR(100) PRIMARY KEY,
            value TEXT NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        """
        CREATE TABLE IF NOT EXISTS migration_history (
            migration_name VARCHAR(100) PRIMARY KEY,
            source_sha256 CHAR(64) NOT NULL,
            completed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
    ]


def initialize_schema(connection: pymysql.Connection) -> None:
    with connection.cursor() as cursor:
        for statement in schema_statements():
            cursor.execute(statement)
        cursor.execute(
            """
            INSERT IGNORE INTO customers(id, name, phone_last4)
            VALUES ('C001', '演示用户', '8821')
            """
        )
        cursor.executemany(
            """
            INSERT IGNORE INTO orders(
                id, customer_id, status, product_name,
                delivered_days_ago, item_condition
            ) VALUES (%s, 'C001', %s, %s, %s, %s)
            """,
            [
                ("ORD1001", "运输中", "无线耳机", None, "未签收"),
                ("ORD1002", "已签收", "机械键盘", 3, "未拆封"),
                ("ORD1003", "已签收", "定制鼠标垫", 12, "已拆封"),
            ],
        )
    connection.commit()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.getenv("MYSQL_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MYSQL_PORT", "3306")))
    parser.add_argument("--user", default=os.getenv("MYSQL_USER", "support_app"))
    parser.add_argument("--database", default=os.getenv("MYSQL_DATABASE", "ecommerce_support"))
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port 必须在 1 到 65535 之间")
    return args


def main() -> None:
    args = parse_args()
    with pymysql.connect(
        host=args.host,
        port=args.port,
        user=args.user,
        password=os.getenv("MYSQL_PASSWORD", "support_dev_password"),
        database=args.database,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=15,
    ) as connection:
        initialize_schema(connection)
    print("MySQL 数据库初始化完成")
    print(f"连接地址: {args.host}:{args.port}")
    print(f"数据库名称: {args.database}")


if __name__ == "__main__":
    main()
