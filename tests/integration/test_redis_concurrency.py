import pytest
import pytest_asyncio
import asyncio
from metered.backends.redis import RedisBackend
from metered.core.types import Strategy
from fakeredis.aioredis import FakeRedis

@pytest_asyncio.fixture
async def redis_backend():
    client = FakeRedis()
    backend = RedisBackend(client)
    yield backend
    await client.flushall()

@pytest.mark.asyncio
async def test_redis_concurrency_fixed_window(redis_backend):
    key = "test_concurrent_fixed"
    
    # Fire 50 requests concurrently with max_tokens=10
    async def make_req():
        return await redis_backend.evaluate(key, max_tokens=10, period=60, cost=1, strategy=Strategy.FIXED_WINDOW)
        
    results = await asyncio.gather(*(make_req() for _ in range(50)))
    
    allowed = sum(1 for r in results if r.allowed)
    assert allowed == 10

@pytest.mark.asyncio
async def test_redis_concurrency_token_bucket(redis_backend):
    key = "test_concurrent_tb"
    
    # Fire 50 requests concurrently with max_tokens=10
    async def make_req():
        return await redis_backend.evaluate(key, max_tokens=10, period=60, cost=1, strategy=Strategy.TOKEN_BUCKET)
        
    results = await asyncio.gather(*(make_req() for _ in range(50)))
    
    allowed = sum(1 for r in results if r.allowed)
    assert allowed == 10

@pytest.mark.asyncio
async def test_redis_concurrency_leaky_bucket(redis_backend):
    key = "test_concurrent_lb"
    
    async def make_req():
        return await redis_backend.evaluate(key, max_tokens=10, period=60, cost=1, strategy=Strategy.LEAKY_BUCKET)
        
    results = await asyncio.gather(*(make_req() for _ in range(50)))
    
    allowed = sum(1 for r in results if r.allowed)
    assert allowed == 10

@pytest.mark.asyncio
async def test_redis_concurrency_sliding_window(redis_backend):
    key = "test_concurrent_sw"
    
    async def make_req():
        return await redis_backend.evaluate(key, max_tokens=10, period=60, cost=1, strategy=Strategy.SLIDING_WINDOW)
        
    results = await asyncio.gather(*(make_req() for _ in range(50)))
    
    allowed = sum(1 for r in results if r.allowed)
    assert allowed == 10
