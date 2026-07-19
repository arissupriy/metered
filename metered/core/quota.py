from typing import Any, Optional
from datetime import datetime
from zoneinfo import ZoneInfo
from .types import QuotaRule, IdentifierType, LimitResult, Strategy
from .backends import BaseBackend
from ..hooks.events import EventDispatcher
import time

class QuotaEngine:
    def __init__(self, backend: BaseBackend, events: Optional[EventDispatcher] = None):
        self.backend = backend
        self.events = events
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
        import calendar
        from datetime import timedelta, datetime as dt, time
        
        if now is None:
            now = dt.now(ZoneInfo(rule.timezone))
            
        tz = now.tzinfo
        
        if rule.reset_period == "daily":
            next_date = now.date() + timedelta(days=1)
            next_reset = dt.combine(next_date, time.min, tzinfo=tz)
            return next_reset.timestamp()
            
        elif rule.reset_period == "weekly":
            days_ahead = 7 - now.weekday()
            next_date = now.date() + timedelta(days=days_ahead)
            next_reset = dt.combine(next_date, time.min, tzinfo=tz)
            return next_reset.timestamp()
            
        elif rule.reset_period == "monthly":
            target_year, target_month = now.year, now.month
            
            if now.day >= rule.reset_day:
                if target_month == 12:
                    target_month, target_year = 1, target_year + 1
                else:
                    target_month += 1
                    
            _, max_days = calendar.monthrange(target_year, target_month)
            target_day = min(rule.reset_day, max_days)
            
            next_date = now.date().replace(year=target_year, month=target_month, day=target_day)
            next_reset = dt.combine(next_date, time.min, tzinfo=tz)
            return next_reset.timestamp()
            
        elif rule.reset_period == "yearly":
            next_date = now.date().replace(year=now.year + 1, month=1, day=1)
            next_reset = dt.combine(next_date, time.min, tzinfo=tz)
            return next_reset.timestamp()
            
        raise ValueError(f"Unknown reset_period: {rule.reset_period}")

    async def check_quota(self, target: str, plan_name: str, cost: int = 1) -> LimitResult:
        if target not in self._plans or plan_name not in self._plans[target]:
            # If no plan exists, we might default to allowed or denied. Default allowed for now.
            return LimitResult(allowed=True, remaining=-1, reset_at=0, retry_after=0)
            
        rule = self._plans[target][plan_name]
        
        # Calculate period dynamically based on reset logic
        now = datetime.now(ZoneInfo(rule.timezone))
        reset_at = self._get_next_reset(rule, now)
        period = int(reset_at - now.timestamp())
        
        key = f"quota:{target}:{plan_name}"
        
        result = await self.backend.evaluate(
            key=key,
            max_tokens=rule.limit,
            period=period,
            cost=cost,
            strategy=Strategy.FIXED_WINDOW
        )
        
        if result.allowed and self.events:
            usage_ratio = (rule.limit - result.remaining) / rule.limit
            for event_name in self.events.handlers:
                if event_name.startswith("quota_warning_"):
                    try:
                        threshold = float(event_name.split("_")[-1])
                        # Basic check: trigger if usage >= threshold
                        if usage_ratio >= threshold:
                            self.events.dispatch(event_name, {
                                "target": target,
                                "plan_name": plan_name,
                                "usage_ratio": usage_ratio,
                                "remaining": result.remaining
                            })
                    except ValueError:
                        pass
                        
        return result
