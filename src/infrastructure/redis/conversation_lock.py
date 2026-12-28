"""Redis 会话租约：原子获取、检查所有权后续期和释放。"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from contextlib import asynccontextmanager, suppress
from uuid import uuid4

from redis.asyncio import Redis

logger = logging.getLogger(__name__)
RENEW_SCRIPT = """if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('pexpire', KEYS[1], ARGV[2]) else return 0 end"""
RELEASE_SCRIPT = """if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1]) else return 0 end"""


class ConversationBusy(Exception):
    """同一会话已有请求正在执行。"""


class ConversationLockUnavailable(Exception):
    """Redis 不可用或租约已丢失。"""


class ConversationLock:
    def __init__(self, client: Redis, thread_id: str, ttl_ms: int = 30000):
        if not thread_id or ttl_ms < 300:
            raise ValueError("会话编号不能为空，锁有效期不能小于 300 毫秒")
        self.client = client
        self.key = "lock:conversation:" + hashlib.sha256(thread_id.encode()).hexdigest()
        self.token = uuid4().hex
        self.ttl_ms = ttl_ms
        self.lost = False
        self._renewal: asyncio.Task | None = None
        self._owner: asyncio.Task | None = None

    async def acquire(self) -> bool:
        return bool(await self.client.set(self.key, self.token, nx=True, px=self.ttl_ms))

    async def renew(self) -> bool:
        return bool(await self.client.eval(RENEW_SCRIPT, 1, self.key, self.token, self.ttl_ms))

    async def release(self) -> bool:
        return bool(await self.client.eval(RELEASE_SCRIPT, 1, self.key, self.token))

    async def _keep_alive(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.ttl_ms / 3000)
                if not await self.renew():
                    raise ConversationLockUnavailable("会话锁已失效")
        except asyncio.CancelledError:
            raise
        except Exception:
            self.lost = True
            logger.warning("会话锁续期失败，正在停止当前请求")
            if self._owner and not self._owner.done():
                self._owner.cancel()

    async def __aenter__(self):
        try:
            acquired = await self.acquire()
        except Exception as error:
            raise ConversationLockUnavailable("Redis 会话锁暂不可用") from error
        if not acquired:
            raise ConversationBusy("当前会话正在处理其他请求，请稍后重试")
        self._owner = asyncio.current_task()
        self._renewal = asyncio.create_task(self._keep_alive())
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if self._renewal:
            self._renewal.cancel()
            with suppress(asyncio.CancelledError):
                await self._renewal
        try:
            await self.release()
        except Exception:
            logger.warning("会话锁释放失败，将等待其过期")
        if self.lost:
            raise ConversationLockUnavailable("会话锁已丢失，请重试") from exc
        return False


@asynccontextmanager
async def conversation_lock(thread_id: str):
    if os.getenv("SESSION_LOCK_ENABLED", "false").strip().lower() != "true":
        yield
        return
    client = Redis.from_url(
        os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    try:
        async with ConversationLock(client, thread_id):
            yield
    finally:
        await client.aclose()
