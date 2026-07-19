from typing import Optional, Callable, Any
from .types import Limit, LimitResult, IdentifierType, QuotaRule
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
