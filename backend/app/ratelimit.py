"""单进程内存滑动窗口限流。

每 IP 每分钟 N 次，超限返回 429 + Retry-After。
单 uvicorn 进程下够用；多副本部署需换成共享存储（如 Redis），届时再抽象。
"""
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


class RateLimiter:
    def __init__(self, per_minute: int = 20):
        self.per_minute = per_minute
        self._hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str) -> int | None:
        """key 在窗口内未满返回 None（并记账）；超限返回需等待的秒数。"""
        now = time.monotonic()
        q = self._hits[key]
        while q and q[0] <= now - 60:
            q.popleft()
        if len(q) >= self.per_minute:
            return max(1, int(q[0] + 60 - now))
        q.append(now)
        return None

    def dependency(self, name: str):
        """生成 FastAPI 依赖：按 接口名:IP 维度限流。"""

        def dep(request: Request) -> None:
            key = f"{name}:{request.client.host if request.client else 'unknown'}"
            retry = self.check(key)
            if retry is not None:
                raise HTTPException(
                    status_code=429,
                    detail="请求过于频繁，请稍后再试",
                    headers={"Retry-After": str(retry)},
                )

        return dep
