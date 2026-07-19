from typing import Protocol, Optional
from .types import LimitResult, Strategy

class BaseBackend(Protocol):
    async def evaluate(
        self, 
        key: str, 
        max_tokens: int, 
        period: float, 
        cost: int, 
        strategy: Strategy
    ) -> LimitResult:
        ...

    async def push_plan(self, target: str, plan_name: str, limit: int, reset_period: str, identifier_type: str, reset_day: int, timezone: str) -> None:
        ...
        
    async def pull_plan(self, target: str, plan_name: str) -> Optional[dict]:
        ...
