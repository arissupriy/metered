from typing import Any, Union, List, Optional
from flask import Flask, request
from werkzeug.exceptions import TooManyRequests
from metered.core.types import Limit, QuotaConfig
from metered.core.limiter import Metered

def setup_metered(app: Flask, meter: Metered, limits: Optional[List[Union[Limit, QuotaConfig]]] = None) -> None:
    """
    Sets up a global before_request hook to apply rate limits and quotas to all Flask routes.
    """
    app.extensions['metered'] = meter
    _limits = limits or []

    @app.before_request
    async def apply_metered_limits() -> None:
        if _limits:
            result = await meter.apply(request, *_limits)
            if not result.allowed:
                exception = TooManyRequests("Global rate limit or quota exceeded")
                exception.headers = { # type: ignore
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(int(result.reset_at)),
                    "Retry-After": str(int(result.retry_after))
                }
                raise exception
