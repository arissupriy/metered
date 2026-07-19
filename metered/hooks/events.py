from typing import Callable, Dict, List, Any
import asyncio

class EventDispatcher:
    def __init__(self) -> None:
        self._handlers: Dict[str, List[Callable]] = {}

    def on_quota_warning(self, threshold: float) -> Callable:
        def decorator(func: Callable) -> Callable:
            self._handlers.setdefault(f"quota_warning_{threshold}", []).append(func)
            return func
        return decorator

    async def emit(self, event_name: str, *args: Any, **kwargs: Any) -> None:
        handlers = self._handlers.get(event_name, [])
        for handler in handlers:
            if asyncio.iscoroutinefunction(handler):
                await handler(*args, **kwargs)
            else:
                handler(*args, **kwargs)
