from functools import wraps
from typing import Callable, Any
from fastapi import Request, HTTPException, status
from metered.core.types import Limit
from metered.core.limiter import Metered

def apply(self: Metered, *limits: Limit) -> Callable:
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            # Find the FastAPI Request object
            request = kwargs.get("request")
            if not request:
                for arg in args:
                    if isinstance(arg, Request):
                        request = arg
                        break
            
            if not request:
                raise ValueError("Metered requires a FastAPI Request object injected into the route.")
            
            # Evaluate all limits
            for limit in limits:
                identifier = limit.identifier(request)
                cost = limit.cost(request) if callable(limit.cost) else limit.cost
                
                key = f"rl:{identifier}:{func.__name__}"
                result = await self.backend.evaluate(
                    key=key,
                    max_tokens=limit.max_tokens,
                    period=limit.period_seconds,
                    cost=cost,
                    strategy=limit.strategy
                )
                
                if not result.allowed:
                    headers = {
                        "X-RateLimit-Limit": str(limit.max_tokens),
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(int(result.reset_at)),
                        "Retry-After": str(int(result.retry_after))
                    }
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="Rate limit exceeded",
                        headers=headers
                    )
            
            return await func(*args, **kwargs)
        return wrapper
    return decorator

# Monkey patch Metered class
Metered.apply = apply # type: ignore
