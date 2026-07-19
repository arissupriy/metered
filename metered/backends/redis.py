from typing import Any, Optional
import time
import math
import uuid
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
        return {0, tonumber(ARGV[2]), math.floor(tonumber(ARGV[3]) * 1000)}
    end
    redis.call("SET", KEYS[1], tonumber(ARGV[1]), "PX", math.floor(tonumber(ARGV[3]) * 1000))
    return {1, tonumber(ARGV[2]) - tonumber(ARGV[1]), math.floor(tonumber(ARGV[3]) * 1000)}
end
"""

TOKEN_BUCKET_LUA = """
local key = KEYS[1]
local cost = tonumber(ARGV[1])
local max_tokens = tonumber(ARGV[2])
local period_sec = tonumber(ARGV[3])
local now = tonumber(ARGV[4])

local tokens = redis.call('HGET', key, 'tokens')
local last_refill = redis.call('HGET', key, 'last_refill')

if not tokens then
    tokens = max_tokens
    last_refill = now
else
    tokens = tonumber(tokens)
    last_refill = tonumber(last_refill)
end

if last_refill > now then
    last_refill = now
end

local elapsed = now - last_refill
local rate = max_tokens / period_sec
local new_tokens = math.min(max_tokens, tokens + (elapsed * rate))

if new_tokens >= cost then
    new_tokens = new_tokens - cost
    redis.call('HSET', key, 'tokens', tostring(new_tokens), 'last_refill', tostring(now))
    redis.call('EXPIRE', key, math.ceil(period_sec))
    return {1, math.floor(new_tokens), 0}
else
    local wait = (cost - new_tokens) / rate
    return {0, math.floor(new_tokens), math.ceil(wait * 1000)}
end
"""

SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local cost = tonumber(ARGV[1])
local max_tokens = tonumber(ARGV[2])
local period = tonumber(ARGV[3])
local now = tonumber(ARGV[4])
local random_id = ARGV[5]

local window_start = now - period
local dropped = redis.call('ZRANGEBYSCORE', key, '-inf', window_start)
local dropped_cost = 0

for i, member in ipairs(dropped) do
    local c = string.match(member, ":(%d+):")
    if c then
        dropped_cost = dropped_cost + tonumber(c)
    end
end

local sum_exists = redis.call('EXISTS', key .. ':sum')
if sum_exists == 1 and dropped_cost > 0 then
    local current_sum_val = tonumber(redis.call('GET', key .. ':sum') or "0")
    if current_sum_val - dropped_cost < 0 then
        redis.call('SET', key .. ':sum', 0)
    else
        redis.call('DECRBY', key .. ':sum', dropped_cost)
    end
end
redis.call('ZREMRANGEBYSCORE', key, '-inf', window_start)

local current_sum = tonumber(redis.call('GET', key .. ':sum') or "0")
if current_sum + cost <= max_tokens then
    redis.call('ZADD', key, now, now .. ":" .. cost .. ":" .. random_id)
    redis.call('INCRBY', key .. ':sum', cost)
    redis.call('EXPIRE', key, math.ceil(period) + 1)
    redis.call('EXPIRE', key .. ':sum', math.ceil(period) + 1)
    return {1, max_tokens - (current_sum + cost), 0}
else
    return {0, max_tokens - current_sum, math.ceil(period * 1000)}
end
"""

LEAKY_BUCKET_LUA = """
local key = KEYS[1]
local cost = tonumber(ARGV[1])
local capacity = tonumber(ARGV[2])
local period_sec = tonumber(ARGV[3])
local now = tonumber(ARGV[4])

local water = redis.call('HGET', key, 'water')
local last_leak = redis.call('HGET', key, 'last_leak')

if not water then
    water = 0
    last_leak = now
else
    water = tonumber(water)
    last_leak = tonumber(last_leak)
end

if last_leak > now then
    last_leak = now
end

local elapsed = now - last_leak
local leak_rate = capacity / period_sec
local leaked = elapsed * leak_rate
water = math.max(0, water - leaked)

if water + cost <= capacity then
    water = water + cost
    redis.call('HSET', key, 'water', tostring(water), 'last_leak', tostring(now))
    redis.call('EXPIRE', key, math.ceil(period_sec))
    return {1, math.floor(capacity - water), 0}
else
    local wait = (water + cost - capacity) / leak_rate
    return {0, math.floor(capacity - water), math.ceil(wait * 1000)}
end
"""


SLIDING_WINDOW_COUNTER_LUA = """
local curr_key = KEYS[1]
local prev_key = KEYS[2]
local cost = tonumber(ARGV[1])
local max_tokens = tonumber(ARGV[2])
local period_ms = tonumber(ARGV[3])
local elapsed_ms = tonumber(ARGV[4])

local curr_count = tonumber(redis.call('GET', curr_key) or '0')
local prev_count = tonumber(redis.call('GET', prev_key) or '0')

-- Weight: how far into the current window we are (0.0 = just started, 1.0 = about to roll)
local weight = 1.0 - (elapsed_ms / period_ms)
if weight < 0 then weight = 0 end
local estimated = math.floor(prev_count * weight) + curr_count

if estimated + cost > max_tokens then
    local retry_ms = period_ms - elapsed_ms
    if retry_ms < 0 then retry_ms = 0 end
    return {0, math.max(0, max_tokens - estimated), math.ceil(retry_ms)}
end

redis.call('INCRBY', curr_key, cost)
redis.call('PEXPIRE', curr_key, math.ceil(period_ms * 2))
return {1, max_tokens - (estimated + cost), 0}
"""

class RedisBackend(BaseBackend):
    def __init__(self, redis_client: Any) -> None:
        self.client = redis_client
        self._scripts = {
            Strategy.FIXED_WINDOW: self.client.register_script(FIXED_WINDOW_LUA),
            Strategy.TOKEN_BUCKET: self.client.register_script(TOKEN_BUCKET_LUA),
            Strategy.SLIDING_WINDOW: self.client.register_script(SLIDING_WINDOW_LUA),
            Strategy.LEAKY_BUCKET: self.client.register_script(LEAKY_BUCKET_LUA),
            Strategy.SLIDING_WINDOW_COUNTER: self.client.register_script(SLIDING_WINDOW_COUNTER_LUA),
        }

    async def evaluate(self, key: str, max_tokens: int, period: float, cost: int, strategy: Strategy) -> LimitResult:
        if cost <= 0:
            raise ValueError(f"Cost must be positive, got {cost}")
            
        now = time.time()
        
        if strategy not in self._scripts:
            raise NotImplementedError(f"Strategy {strategy} not supported")
            
        script = self._scripts[strategy]
        
        try:
            if strategy == Strategy.FIXED_WINDOW:
                allowed, remaining, pttl = await script(keys=[key], args=[cost, max_tokens, period])
                reset_at = now + (pttl / 1000.0)
                retry_after = (pttl / 1000.0) if not allowed else 0.0
            
            elif strategy in (Strategy.TOKEN_BUCKET, Strategy.LEAKY_BUCKET):
                allowed, remaining, pttl = await script(keys=[key], args=[cost, max_tokens, period, now])
                reset_at = now + period
                retry_after = (pttl / 1000.0) if not allowed else 0.0
                
            elif strategy == Strategy.SLIDING_WINDOW:
                random_id = f"{uuid.uuid4()}:{time.time_ns()}"
                allowed, remaining, pttl = await script(keys=[key], args=[cost, max_tokens, period, now, random_id])
                reset_at = now + period
                retry_after = (pttl / 1000.0) if not allowed else 0.0

            elif strategy == Strategy.SLIDING_WINDOW_COUNTER:
                # Bucket key is segmented by current window (floor to period)
                period_ms = period * 1000
                window_id = int(now / period)
                curr_key = f"{key}:swc:curr:{window_id}"
                prev_key = f"{key}:swc:prev:{window_id - 1}"
                elapsed_ms = (now - (window_id * period)) * 1000
                allowed, remaining, pttl = await script(
                    keys=[curr_key, prev_key],
                    args=[cost, max_tokens, period_ms, elapsed_ms]
                )
                reset_at = (window_id + 1) * period
                retry_after = (pttl / 1000.0) if not allowed else 0.0
                
            return LimitResult(bool(allowed), int(remaining), reset_at, retry_after)
            
        except Exception as e:
            import logging
            logging.getLogger("metered").error(f"Redis backend evaluation failed: {e}")
            # Fail-safe mode: reject request on Redis failure to prevent abuse,
            # or allow it if you prefer high-availability. Here we follow fail-safe:
            return LimitResult(False, 0, now + period, period)
        
    async def push_event(self, queue: str, event_name: str, payload: dict[str, Any]) -> None:
        import json
        data = {
            "event": event_name,
            "payload": payload,
            "timestamp": time.time()
        }
        await self.client.lpush(queue, json.dumps(data))
        
    async def pop_event(self, queue: str, timeout: int = 0) -> Any:
        # BRPOP returns a tuple (queue_name, data)
        result = await self.client.brpop(queue, timeout=timeout)
        if result:
            data = result[1]
            unique_id = str(uuid.uuid4())
            await self.client.setex(f"event:{unique_id}", 30, data)
            return (unique_id, data)
        return None

    async def ack_event(self, unique_id: str) -> None:
        await self.client.delete(f"event:{unique_id}")

    async def nack_event(self, unique_id: str, requeue: bool = True) -> None:
        data = await self.client.get(f"event:{unique_id}")
        await self.client.delete(f"event:{unique_id}")
        if requeue and data:
            await self.client.lpush("metered_events", data)
    async def increment_usage(self, key: str, cost: int, retention_days: int) -> None:
        await self.client.incrby(key, cost)
        # Only set expire if it's a new key, or we can just always set it
        await self.client.expire(key, retention_days * 86400)

    async def push_plan(self, target: str, plan_name: str, limit: int, reset_period: str, identifier_type: str, reset_day: int, timezone: str) -> None:
        key = f"metered:plan:{target}:{plan_name}"
        data = {
            "limit": str(limit),
            "reset_period": reset_period,
            "identifier_type": identifier_type,
            "reset_day": str(reset_day),
            "timezone": timezone
        }
        await self.client.hset(key, mapping=data)

    async def pull_plan(self, target: str, plan_name: str) -> Optional[dict]:
        key = f"metered:plan:{target}:{plan_name}"
        data = await self.client.hgetall(key)
        if not data:
            return None
        
        # Redis hgetall returns bytes if not decode_responses=True, but we assume it might be strings or bytes
        # Let's decode if needed
        def _decode(val):
            return val.decode('utf-8') if isinstance(val, bytes) else val
            
        return {
            "limit": int(_decode(data.get(b"limit", data.get("limit", 0)))),
            "reset_period": _decode(data.get(b"reset_period", data.get("reset_period", ""))),
            "identifier_type": _decode(data.get(b"identifier_type", data.get("identifier_type", ""))),
            "reset_day": int(_decode(data.get(b"reset_day", data.get("reset_day", 1)))),
            "timezone": _decode(data.get(b"timezone", data.get("timezone", "UTC")))
        }
