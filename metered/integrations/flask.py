from functools import wraps
from typing import Callable, Any
from flask import request
from werkzeug.exceptions import TooManyRequests
from metered.core.types import Limit
from metered.core.limiter import Metered

def apply_flask(self: Metered, *limits: Limit) -> Callable:
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            # Note: evaluate is async, so in Flask > 2.0 we must use async routes or an event loop runner.
            # Assuming the user uses Flask 2.0+ async routes:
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
                    # Flask exceptions can take response headers if handled custom, 
                    # but typically TooManyRequests allows setting a retry_after
                    exception = TooManyRequests(description="Rate limit exceeded")
                    # werkzeug's TooManyRequests doesn't easily accept arbitrary headers natively without a response object,
                    # but we can attach them to be handled by an error handler, or return a custom response.
                    # We will attach standard headers to the exception for custom error handlers to read if needed.
                    exception.headers = { # type: ignore
                        "X-RateLimit-Limit": str(limit.max_tokens),
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(int(result.reset_at)),
                        "Retry-After": str(int(result.retry_after))
                    }
                    raise exception
            
            return await func(*args, **kwargs)
        return wrapper
    return decorator

# Monkey patch Metered class for flask
Metered.apply_flask = apply_flask # type: ignore
