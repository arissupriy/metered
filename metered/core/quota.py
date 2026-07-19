from typing import Any, Optional
from datetime import datetime
from zoneinfo import ZoneInfo
from .types import QuotaRule, IdentifierType, LimitResult
from .backends import BaseBackend
import time

class QuotaEngine:
    def __init__(self, backend: BaseBackend):
        self.backend = backend
        # In a real distributed environment, plans would be stored in the DB/Redis.
        # For simplicity, we cache them in memory per instance for quick lookup.
        self._plans: dict[str, dict[str, QuotaRule]] = {}  # target -> plan_name -> rule

    async def set_plan(
        self,
        target: str,
        plan_name: str,
        limit: int,
        reset_period: str,
        identifier_type: IdentifierType,
        reset_day: int = 1,
        timezone: str = "UTC"
    ) -> None:
        if not isinstance(identifier_type, IdentifierType):
            raise TypeError(
                f"Quota identifier must be IdentifierType enum, got {type(identifier_type).__name__}. "
                f"Callables are NOT allowed for quota (must be persisted)."
            )
            
        if target not in self._plans:
            self._plans[target] = {}
            
        self._plans[target][plan_name] = QuotaRule(
            plan_name=plan_name,
            limit=limit,
            reset_period=reset_period,
            reset_day=reset_day,
            timezone=timezone,
            identifier_type=identifier_type
        )
        # TODO: Persist plan config to backend

    def _get_next_reset(self, rule: QuotaRule, now: Optional[datetime] = None) -> float:
        if now is None:
            now = datetime.now(ZoneInfo(rule.timezone))
            
        # Simplistic logic for demonstration (assuming monthly for now)
        if rule.reset_period == "monthly":
            # Next month, day `reset_day`, 00:00:00
            if now.month == 12:
                next_reset = now.replace(year=now.year + 1, month=1, day=rule.reset_day, hour=0, minute=0, second=0, microsecond=0)
            else:
                next_reset = now.replace(month=now.month + 1, day=rule.reset_day, hour=0, minute=0, second=0, microsecond=0)
            return next_reset.timestamp()
            
        # Fallback to simple +30 days if unrecognized
        return now.timestamp() + (30 * 24 * 3600)

    async def check_quota(self, target: str, plan_name: str, cost: int = 1) -> LimitResult:
        if target not in self._plans or plan_name not in self._plans[target]:
            # If no plan exists, we might default to allowed or denied. Default allowed for now.
            return LimitResult(allowed=True, remaining=-1, reset_at=0, retry_after=0)
            
        rule = self._plans[target][plan_name]
        
        # Calculate period dynamically based on reset logic
        now = datetime.now(ZoneInfo(rule.timezone))
        reset_at = self._get_next_reset(rule, now)
        period = reset_at - now.timestamp()
        
        key = f"quota:{target}:{plan_name}"
        
        # We reuse the backend's FIXED_WINDOW strategy for quotas (monthly window)
        from .types import Strategy
        return await self.backend.evaluate(
            key=key,
            max_tokens=rule.limit,
            period=period,
            cost=cost,
            strategy=Strategy.FIXED_WINDOW
        )
