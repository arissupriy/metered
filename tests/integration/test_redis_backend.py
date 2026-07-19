import pytest
import time
from fakeredis import FakeAsyncRedis
from metered.backends.redis import RedisBackend
from metered.core.types import Strategy

@pytest.mark.asyncio
async def test_redis_fixed_window():
    client = FakeAsyncRedis()
    backend = RedisBackend(client)
    
    # max 10 tokens, cost 1, 60s
    res = await backend.evaluate("user_1", max_tokens=10, period=60, cost=1, strategy=Strategy.FIXED_WINDOW)
    assert res.allowed is True
    assert res.remaining == 9
    
    res2 = await backend.evaluate("user_1", max_tokens=10, period=60, cost=9, strategy=Strategy.FIXED_WINDOW)
    assert res2.allowed is True
    assert res2.remaining == 0
    
    res3 = await backend.evaluate("user_1", max_tokens=10, period=60, cost=1, strategy=Strategy.FIXED_WINDOW)
    assert res3.allowed is False
