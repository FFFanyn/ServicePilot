"""本地客服记忆。只保存枚举值，原文留在会话检查点。"""

import hashlib
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "conversation_memory.sqlite3"
TOPICS = (
    "耳机",
    "手机商品",
    "电脑",
    "左耳无声",
    "右耳无声",
    "质量问题",
    "破损",
    "缺件",
    "换货",
    "退货",
    "退款",
    "物流",
    "延迟",
    "发票",
    "保修",
    "投诉",
    "工单",
    "订单",
)
PREFIX = "private-"


def resolve_scope(thread: str, key: str | None) -> tuple[str, str | None]:
    if thread.startswith(PREFIX):
        raise ValueError("请提供外部会话编号")
    if key is None:
        return thread, None
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("记忆密钥应为 64 位小写十六进制字符串")
    owner = hashlib.sha256(key.encode()).hexdigest()
    scoped = hashlib.sha256(f"{owner}:{thread}".encode()).hexdigest()
    return PREFIX + scoped, owner


def topics(text: str) -> list[str]:
    text = re.sub(r"([左右]耳)(?:没有声音|没声音|不响)", r"\1无声", text)
    return [word for word in TOPICS if word in text]


def update_memory(owner: str, text: str, *, now: int | None = None) -> str:
    now = int(time.time()) if now is None else now
    text = text.strip().rstrip("。！!")
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS profiles (
            owner TEXT PRIMARY KEY, style TEXT, topic TEXT, expires INTEGER)""")
        db.execute(
            "UPDATE profiles SET topic=NULL, expires=NULL WHERE owner=? AND expires <= ?",
            (owner, now),
        )
        if text in ("清除长期记忆", "忘记我的偏好"):
            if text == "清除长期记忆":
                db.execute("DELETE FROM profiles WHERE owner=?", (owner,))
            else:
                db.execute("UPDATE profiles SET style=NULL WHERE owner=?", (owner,))
            return "已清除长期记忆。" if text == "清除长期记忆" else "已清除回答偏好。"
        style = re.fullmatch(
            r"(?:请)?(?:以后|记住我喜欢|记住我的偏好[：:])(?:请)?(?:回答|回复)?"
            r"(简洁|简短|详细)(?:一点|一些|回答|回复|的回答)?",
            text.split("，")[0],
        )
        if style:
            value = "详细" if style[1] == "详细" else "简洁"
            db.execute(
                """INSERT INTO profiles(owner,style) VALUES(?,?)
                ON CONFLICT(owner) DO UPDATE SET style=excluded.style""",
                (owner, value),
            )
        found = topics(text)
        if found and not re.search("上次|之前|昨天|继续|记忆|忘记", text):
            db.execute(
                """INSERT INTO profiles(owner,topic,expires) VALUES(?,?,?)
                ON CONFLICT(owner) DO UPDATE SET topic=excluded.topic, expires=excluded.expires""",
                (owner, "、".join(found), now + 7 * 86400),
            )
        row = db.execute("SELECT style,topic FROM profiles WHERE owner=?", (owner,)).fetchone()
        if not row:
            return ""
        preference, topic = row
        return (f"回答偏好为{preference}。" if preference else "") + (
            f"最近咨询主题为{topic}，仅在用户追问时用于澄清。" if topic else ""
        )
