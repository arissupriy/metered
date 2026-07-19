import pytest
import time
from metered.backends.memory import InMemoryBackend
from metered.core.types import Strategy

@pytest.mark.asyncio
async def test_fixed_window_memory_backend():
    backend = InMemoryBackend()
    now = time.time()
    
    # First request: 10 max, cost 1, 60s period
    res = await backend.evaluate("user_1", max_tokens=10, period=60, cost=1, strategy=Strategy.FIXED_WINDOW)
    assert res.allowed is True
    assert res.remaining == 9
    
    # Exhaust tokens
    res2 = await backend.evaluate("user_1", max_tokens=10, period=60, cost=9, strategy=Strategy.FIXED_WINDOW)
    assert res2.allowed is True
    assert res2.remaining == 0
    
    # Rejected request
    res3 = await backend.evaluate("user_1", max_tokens=10, period=60, cost=1, strategy=Strategy.FIXED_WINDOW)
    assert res3.allowed is False
