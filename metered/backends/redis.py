from typing import Any
import time
from metered.core.backends import BaseBackend
from metered.core.types import LimitResult, Strategy

FIXED_WINDOW_LUA = """
local current = redis.call("GET", KEYS[1])
if current then
    if tonumber(current) + tonumber(ARGV[1]) > tonumber(ARGV[2]) then
        return {0, tonumber(ARGV[2]) - tonumber(current), redis.call("PTTL", KEYS[1])}
    end
    redis.call("INCRBY", KEYS[1], tonumber(ARGV[1]))
    return {1, tonumber(ARGV[2]) - tonumber(current) - tonumber(ARGV[1]), redis.call("PTTL", KEYS[1])}
else
    if tonumber(ARGV[1]) > tonumber(ARGV[2]) then
        return {0, tonumber(ARGV[2]), tonumber(ARGV[3]) * 1000}
    end
    redis.call("SET", KEYS[1], tonumber(ARGV[1]), "PX", tonumber(ARGV[3]) * 1000)
    return {1, tonumber(ARGV[2]) - tonumber(ARGV[1]), tonumber(ARGV[3]) * 1000}
end
"""

class RedisBackend(BaseBackend):
    def __init__(self, redis_client: Any) -> None:
        self.client = redis_client
        self._fixed_script = self.client.register_script(FIXED_WINDOW_LUA)

    async def evaluate(self, key: str, max_tokens: int, period: float, cost: int, strategy: Strategy) -> LimitResult:
        now = time.time()
        if strategy == Strategy.FIXED_WINDOW:
            allowed, remaining, pttl = await self._fixed_script(
                keys=[key],
                args=[cost, max_tokens, period]
            )
            reset_at = now + (pttl / 1000.0)
            retry_after = (pttl / 1000.0) if not allowed else 0.0
            return LimitResult(bool(allowed), int(remaining), reset_at, retry_after)
            
        raise NotImplementedError(f"Strategy {strategy} in Redis not implemented in Phase 2 Alpha")
