import asyncio
from functools import wraps
from typing import Callable, Any, Union
from fastapi import Request, HTTPException, status
from metered.core.types import Limit, Quota
from metered.core.limiter import Metered

def apply(self: Metered, *rules: Union[Limit, Quota]) -> Callable:
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            request = kwargs.get("request")
            if not request:
                for arg in args:
                    if hasattr(arg, "client"):
                        request = arg
                        break
            
            if not request:
                raise ValueError("Metered requires a FastAPI Request object injected into the route.")
            
            for rule in rules:
                if isinstance(rule.identifier, Callable):
                    identifier_res = rule.identifier(request)
                    if asyncio.iscoroutine(identifier_res):
                        identifier = await identifier_res
                    else:
                        identifier = identifier_res
                else:
                    identifier = request.client.host if request.client else "unknown"
                
                if callable(rule.cost):
                    cost_res = rule.cost(request)
                    if asyncio.iscoroutine(cost_res):
                        cost = await cost_res
                    else:
                        cost = cost_res
                else:
                    cost = rule.cost
                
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
                    headers = {
                        "X-RateLimit-Limit": str(rule.max_tokens) if isinstance(rule, Limit) else "",
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(int(result.reset_at)),
                        "Retry-After": str(int(result.retry_after))
                    }
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="Rate limit exceeded" if isinstance(rule, Limit) else "Quota exceeded",
                        headers=headers
                    )
            
            return await func(*args, **kwargs)
        return wrapper
    return decorator

# Monkey patch Metered class
Metered.apply = apply # type: ignore
