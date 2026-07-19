import asyncio
from typing import Callable, Any, Union, List, Optional
from fastapi import Request, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware
from metered.core.types import Limit, QuotaConfig
from metered.core.limiter import Metered

class MeteredMiddleware(BaseHTTPMiddleware):
    """
    Global middleware to apply rate limits and quotas to all FastAPI routes.
    """
    def __init__(
        self, 
        app: Any, 
        meter: Metered, 
        limits: Optional[List[Union[Limit, QuotaConfig]]] = None
    ):
        super().__init__(app)
        self.meter = meter
        self.limits = limits or []

    async def dispatch(self, request: Request, call_next: Callable) -> Any:
        if self.limits:
            result = await self.meter.apply(request, *self.limits)
            if not result.allowed:
                headers = {
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(int(result.reset_at)),
                    "Retry-After": str(int(result.retry_after))
                }
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Global rate limit or quota exceeded",
                    headers=headers
                )
                
        return await call_next(request)

