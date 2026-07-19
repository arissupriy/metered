import asyncio
import math
from typing import Optional, Callable, Any, Union
from .types import Limit, LimitResult, IdentifierType, QuotaRule, QuotaConfig, Strategy
from .backends import BaseBackend
from ..hooks.events import EventDispatcher
from .quota import QuotaEngine

class Metered:
    def __init__(
        self, 
        backend: Optional[BaseBackend] = None,
        quota_backend: Optional[BaseBackend] = None,
        global_identifier: Optional[Callable[[Any], str]] = None
    ):
        # Default to InMemoryBackend if none provided
        if backend is None:
            from ..backends.memory import InMemoryBackend
            backend = InMemoryBackend()
            
        self.backend = backend
        self.quota_backend = quota_backend or backend
        self.global_identifier = global_identifier
        self.events = EventDispatcher()
        self.quotas = QuotaEngine(self.quota_backend, self.events)
        
        from ..analytics.tracker import UsageTracker
        from ..analytics.models import AnalyticsConfig
        self.analytics = UsageTracker(self.quota_backend, AnalyticsConfig())

    async def apply(self, request: Any, *rules: Union[Limit, QuotaConfig]) -> LimitResult:
        import asyncio
        results = []
        for rule in rules:
            if callable(rule.identifier):
                identifier_res = rule.identifier(request)
                if asyncio.iscoroutine(identifier_res):
                    identifier = await identifier_res
                else:
                    identifier = identifier_res
            else:
                identifier = request.client.host if getattr(request, "client", None) else "unknown"
            
            if callable(rule.cost):
                cost_res = rule.cost(request)
                if asyncio.iscoroutine(cost_res):
                    cost = await cost_res
                else:
                    cost = cost_res
            else:
                cost = rule.cost
            
            if isinstance(rule, Limit):
                key = f"rl:{identifier}:{rule.period_seconds}:{rule.strategy.value}"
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
                
            if result.allowed:
                await self.analytics.track(identifier, cost)
                
            results.append(result)
            
        for result in results:
            if not result.allowed:
                return result
        return results[-1] if results else LimitResult(True, -1, 0, 0)

    def limit(
        self,
        max_tokens: int,
        period: float,
        strategy: Strategy = Strategy.TOKEN_BUCKET,
        identifier: Union[IdentifierType, Callable[[Any], str], None] = None,
        header_name: Optional[str] = None,
        cost: Union[int, Callable[[Any], int], None] = None
    ):
        from functools import wraps
        rule = Limit(
            max_tokens=max_tokens,
            period_seconds=period,
            strategy=strategy,
            identifier=identifier or self.global_identifier or IdentifierType.IP_ADDRESS,
            header_name=header_name,
            cost=cost or 1
        )
        def decorator(func: Callable) -> Callable:
            @wraps(func)
            async def wrapper(*args: Any, **kwargs: Any) -> Any:
                # Find request
                request = kwargs.get("request")
                if not request:
                    for arg in args:
                        if hasattr(arg, "client"):
                            request = arg
                            break
                if not request:
                    # Fallback to flask request
                    try:
                        from flask import request as flask_req
                        if flask_req:
                            request = flask_req
                    except ImportError:
                        pass
                        
                if not request:
                    raise ValueError("Metered decorators require a Request object.")
                    
                result = await self.apply(request, rule)
                if not result.allowed:
                    headers = {
                        "X-RateLimit-Limit": str(max_tokens),
                        "X-RateLimit-Remaining": str(result.remaining),
                        "X-RateLimit-Reset": str(int(result.reset_at)),
                        "Retry-After": str(math.ceil(result.retry_after))
                    }
                    try:
                        from fastapi import HTTPException
                        raise HTTPException(status_code=429, detail="Rate limit exceeded", headers=headers)
                    except ImportError:
                        pass
                    
                    try:
                        from werkzeug.exceptions import TooManyRequests
                        exception = TooManyRequests("Rate limit exceeded")
                        exception.headers = headers # type: ignore
                        raise exception
                    except ImportError:
                        pass
                        
                    raise Exception("Rate limit exceeded")
                return await func(*args, **kwargs) if asyncio.iscoroutinefunction(func) else func(*args, **kwargs)
            return wrapper
        return decorator

    def quota(
        self,
        plan_name: str,
        cost: Union[int, Callable[[Any], int], None] = None,
        identifier: Union[IdentifierType, Callable[[Any], str], None] = None
    ):
        from functools import wraps
        rule = QuotaConfig(
            plan_name=plan_name,
            identifier=identifier or self.global_identifier or IdentifierType.USER_ID,
            cost=cost or 1
        )
        def decorator(func: Callable) -> Callable:
            @wraps(func)
            async def wrapper(*args: Any, **kwargs: Any) -> Any:
                # Find request
                request = kwargs.get("request")
                if not request:
                    for arg in args:
                        if hasattr(arg, "client"):
                            request = arg
                            break
                if not request:
                    # Fallback to flask request
                    try:
                        from flask import request as flask_req
                        if flask_req:
                            request = flask_req
                    except ImportError:
                        pass
                        
                if not request:
                    raise ValueError("Metered decorators require a Request object.")
                    
                result = await self.apply(request, rule)
                if not result.allowed:
                    headers = {
                        "X-RateLimit-Remaining": str(result.remaining),
                        "X-RateLimit-Reset": str(int(result.reset_at)),
                        "Retry-After": str(math.ceil(result.retry_after))
                    }
                    try:
                        from fastapi import HTTPException
                        raise HTTPException(status_code=429, detail="Quota exceeded", headers=headers)
                    except ImportError:
                        pass
                    
                    try:
                        from werkzeug.exceptions import TooManyRequests
                        exception = TooManyRequests("Quota exceeded")
                        exception.headers = headers # type: ignore
                        raise exception
                    except ImportError:
                        pass
                        
                    raise Exception("Quota exceeded")
                return await func(*args, **kwargs) if asyncio.iscoroutinefunction(func) else func(*args, **kwargs)
            return wrapper
        return decorator
