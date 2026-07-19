import asyncio
from functools import wraps
from typing import Callable, Any, Union
from flask import request
from werkzeug.exceptions import TooManyRequests
from metered.core.types import Limit, Quota
from metered.core.limiter import Metered

def apply(self: Metered, *rules: Union[Limit, Quota]) -> Callable:
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            for rule in rules:
                if isinstance(rule.identifier, Callable):
                    identifier = rule.identifier(request)
                else:
                    identifier = request.remote_addr or "unknown"
                    
                cost = rule.cost(request) if callable(rule.cost) else rule.cost
                
                if isinstance(rule, Limit):
                    key = f"rl:{identifier}:{func.__name__}:{rule.period_seconds}:{rule.strategy.value}"
                    result = await self.backend.evaluate(
                        key=key,
                        max_tokens=rule.max_tokens,
                        period=rule.period_seconds,
                        cost=cost,
                        strategy=rule.strategy
                    )
                else:
                    result = await self.quotas.check_quota(
                        target=identifier,
                        plan_name=rule.plan_name,
                        cost=cost
                    )
                    
                # Track analytics usage if request goes through
                if result.allowed:
                    await self.analytics.track(identifier, cost)
                    
                if not result.allowed:
                    exception = TooManyRequests(
                        description="Rate limit exceeded" if isinstance(rule, Limit) else "Quota exceeded"
                    )
                    exception.headers = { # type: ignore
                        "X-RateLimit-Limit": str(rule.max_tokens) if isinstance(rule, Limit) else "",
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(int(result.reset_at)),
                        "Retry-After": str(int(result.retry_after))
                    }
                    raise exception
            
            if asyncio.iscoroutinefunction(func):
                return await func(*args, **kwargs)
            return func(*args, **kwargs)
        return wrapper
    return decorator

# Monkey patch Metered class for flask
Metered.apply = apply # type: ignore
