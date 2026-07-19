import pytest
from datetime import datetime
from zoneinfo import ZoneInfo
from metered.core.quota import QuotaEngine
from metered.backends.memory import InMemoryBackend
from metered.core.types import IdentifierType, QuotaRule

@pytest.fixture
def engine():
    return QuotaEngine(InMemoryBackend())

@pytest.mark.asyncio
async def test_quota_engine_invalid_identifier(engine):
    with pytest.raises(TypeError):
        await engine.set_plan(
            target="user1", 
            plan_name="pro", 
            limit=100, 
            reset_period="monthly", 
            identifier_type=lambda x: "user1"
        )

@pytest.mark.asyncio
async def test_quota_engine_set_plan(engine):
    await engine.set_plan(
        target="user1", 
        plan_name="pro", 
        limit=100, 
        reset_period="monthly", 
        identifier_type=IdentifierType.USER_ID
    )
    
    assert "user1" in engine._plans
    assert engine._plans["user1"]["pro"].limit == 100

@pytest.mark.asyncio
async def test_quota_engine_check(engine):
    await engine.set_plan(
        target="user1", 
        plan_name="pro", 
        limit=100, 
        reset_period="monthly", 
        identifier_type=IdentifierType.USER_ID
    )
    
    # Cost 50 -> remaining 50
    res = await engine.check_quota("user1", "pro", cost=50)
    assert res.allowed is True
    assert res.remaining == 50
    
    # Cost 60 -> denies (110 > 100)
    res = await engine.check_quota("user1", "pro", cost=60)
    assert res.allowed is False
    
    # Not found target gets default allowed for now
    res2 = await engine.check_quota("user2", "pro", cost=5000)
    assert res2.allowed is True
