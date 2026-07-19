from typing import Optional, Any
import time
from datetime import datetime
from .models import AnalyticsConfig
from ..core.backends import BaseBackend

class UsageTracker:
    def __init__(self, backend: BaseBackend, config: Optional[AnalyticsConfig] = None):
        self.backend = backend
        self.config = config or AnalyticsConfig()

    async def track(self, target: str, cost: int, timestamp: Optional[float] = None) -> None:
        if timestamp is None:
            timestamp = time.time()
            
        dt = datetime.fromtimestamp(timestamp)
        
        if self.config.granularity == "hourly":
            time_key = dt.strftime("%Y-%m-%d:%H")
        else:
            time_key = dt.strftime("%Y-%m-%d")
            
        key = f"metered:usage:{target}:{time_key}"
        
        if hasattr(self.backend, "increment_usage"):
            await self.backend.increment_usage(key, cost, self.config.retention_days) # type: ignore

    async def get_usage(self, target: str, start_ts: float, end_ts: float) -> int:
        """Helper to query usage if backend supports it"""
        return 0
