from typing import Protocol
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
