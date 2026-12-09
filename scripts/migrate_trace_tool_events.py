"""为现有 agent_run_events 添加工具追踪字段，可安全重复运行。"""

from pathlib import Path
import sys

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env")

from customer_support.mysql_store import _connect  # noqa: E402


def main() -> None:
    columns = {
        "status": "VARCHAR(20) NULL",
        "duration_ms": "DECIMAL(12, 2) NULL",
        "error_type": "VARCHAR(100) NULL",
        "outcome": "VARCHAR(32) NULL",
    }
    with _connect() as connection, connection.cursor() as cursor:
        cursor.execute("SHOW COLUMNS FROM agent_run_events")
        existing = {row["Field"] for row in cursor.fetchall()}
        for name, definition in columns.items():
            if name not in existing:
                # 字段名和类型来自上方固定白名单，并非用户输入。
                cursor.execute(f"ALTER TABLE agent_run_events ADD COLUMN `{name}` {definition}")
                print(f"已添加字段：{name}")
        connection.commit()
    print("工具追踪字段已就绪")


if __name__ == "__main__":
    main()
