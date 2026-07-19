import pytest
import time
import asyncio
from metered.backends.memory import InMemoryBackend
from metered.core.types import Strategy

@pytest.mark.asyncio
async def test_token_bucket_memory():
    backend = InMemoryBackend()
    
    # First request: 10 max, cost 1, 60s period
    res = await backend.evaluate("tb_1", max_tokens=10, period=60, cost=1, strategy=Strategy.TOKEN_BUCKET)
    assert res.allowed is True
    assert res.remaining == 9
    
    # Drain
    res2 = await backend.evaluate("tb_1", max_tokens=10, period=60, cost=9, strategy=Strategy.TOKEN_BUCKET)
    assert res2.allowed is True
    assert res2.remaining == 0
    
    # Denied
    res3 = await backend.evaluate("tb_1", max_tokens=10, period=60, cost=1, strategy=Strategy.TOKEN_BUCKET)
    assert res3.allowed is False

@pytest.mark.asyncio
async def test_sliding_window_memory():
    backend = InMemoryBackend()
    res = await backend.evaluate("sw_1", max_tokens=5, period=1, cost=5, strategy=Strategy.SLIDING_WINDOW)
    assert res.allowed is True
    assert res.remaining == 0
    
    res2 = await backend.evaluate("sw_1", max_tokens=5, period=1, cost=1, strategy=Strategy.SLIDING_WINDOW)
    assert res2.allowed is False
    
    await asyncio.sleep(1.05)
    res3 = await backend.evaluate("sw_1", max_tokens=5, period=1, cost=1, strategy=Strategy.SLIDING_WINDOW)
    assert res3.allowed is True

@pytest.mark.asyncio
async def test_leaky_bucket_memory():
    backend = InMemoryBackend()
    # 10 capacity, leaks out in 1 second (10 tokens/sec)
    res = await backend.evaluate("lb_1", max_tokens=10, period=1, cost=10, strategy=Strategy.LEAKY_BUCKET)
    assert res.allowed is True
    
    res2 = await backend.evaluate("lb_1", max_tokens=10, period=1, cost=1, strategy=Strategy.LEAKY_BUCKET)
    assert res2.allowed is False
    
    await asyncio.sleep(0.15)
    res3 = await backend.evaluate("lb_1", max_tokens=10, period=1, cost=1, strategy=Strategy.LEAKY_BUCKET)
    assert res3.allowed is True
