import os

import pymysql
from pymysql.cursors import DictCursor


def _connect() -> pymysql.Connection:
    """Open a short-lived connection using local MySQL environment variables."""
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "support_app"),
        password=os.getenv("MYSQL_PASSWORD", "support_dev_password"),
        database=os.getenv("MYSQL_DATABASE", "ecommerce_support"),
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=10,
        read_timeout=10,
        write_timeout=10,
    )
