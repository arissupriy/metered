from typing import Callable, Dict, List, Any, Optional
import asyncio
import json
from dataclasses import dataclass
from metered.core.backends import BaseBackend

@dataclass
class EventConfig:
    persist: bool = False
    queue: str = "metered_events"
    retry_backoff: str = "exponential"

class EventDispatcher:
    def __init__(self) -> None:
        self.handlers: Dict[str, List[Callable]] = {}
        self.config = EventConfig()
        self._backend: Optional[BaseBackend] = None

    def configure(self, backend: BaseBackend, persist: bool = False, queue: str = "metered_events", retry_backoff: str = "exponential") -> None:
        self._backend = backend
        self.config = EventConfig(persist=persist, queue=queue, retry_backoff=retry_backoff)

    def on_quota_warning(self, threshold: float = 0.8) -> Callable:
        def decorator(func: Callable) -> Callable:
            event_name = f"quota_warning_{threshold}"
            if event_name not in self.handlers:
                self.handlers[event_name] = []
            self.handlers[event_name].append(func)
            return func
        return decorator

    def dispatch(self, event_name: str, payload: Dict[str, Any]) -> None:
        # If persistence is enabled and backend supports outbox, push it
        if self.config.persist and self._backend:
            # We assume backend has a push_event method if it supports outbox
            if hasattr(self._backend, "push_event"):
                asyncio.create_task(
                    self._backend.push_event(self.config.queue, event_name, payload) # type: ignore
                )
                return
                
        # Fallback to in-memory processing
        self._process_memory_event(event_name, payload)

    def _process_memory_event(self, event_name: str, payload: Dict[str, Any]) -> None:
        if event_name in self.handlers:
            for handler in self.handlers[event_name]:
                # Wrap in asyncio task to not block the main request
                asyncio.create_task(handler(**payload))
                
    async def start_worker(self) -> None:
        """Background loop to process events from the outbox queue."""
        if not self.config.persist or not self._backend or not hasattr(self._backend, "pop_event"):
            raise ValueError("Backend does not support outbox queues or persistence is disabled")
            
        print(f"[*] Starting Event Worker on queue: {self.config.queue}")
        while True:
            try:
                # Assuming pop_event blocks until an item is available
                data_str = await self._backend.pop_event(self.config.queue) # type: ignore
                if data_str:
                    data = json.loads(data_str)
                    self._process_memory_event(data["event"], data["payload"])
            except Exception as e:
                print(f"[!] Worker Error: {e}")
                await asyncio.sleep(1)
