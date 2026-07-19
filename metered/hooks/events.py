from typing import Callable, Dict, List, Any, Optional, Protocol, Tuple
import asyncio
import json
import time
import logging
from dataclasses import dataclass
from metered.core.backends import BaseBackend

logger = logging.getLogger("metered.events")

class EventOutboxBackend(Protocol):
    """Protocol for backends supporting event persistence."""
    async def push_event(self, queue: str, event_name: str, payload: dict) -> None: ...
    async def pop_event(self, queue: str, timeout: int) -> Optional[Tuple[str, bytes]]: ...
    async def ack_event(self, unique_id: str) -> None: ...
    async def nack_event(self, unique_id: str, requeue: bool = True) -> None: ...

@dataclass
class EventConfig:
    persist: bool = False
    queue: str = "metered_events"
    retry_backoff: str = "exponential"
    max_retries: int = 3
    cooldown_seconds: int = 3600  # Default 1 hour between same-event notifications

class EventDispatcher:
    def __init__(self) -> None:
        self.handlers: Dict[str, List[Callable]] = {}
        self.config = EventConfig()
        self._backend: Optional[EventOutboxBackend] = None
        self._notified: Dict[str, float] = {}  # key -> last_notification_timestamp
        self._shutdown_event: Optional[asyncio.Event] = None

    def configure(
        self,
        backend: EventOutboxBackend,
        persist: bool = False,
        queue: str = "metered_events",
        retry_backoff: str = "exponential",
        max_retries: int = 3,
        cooldown_seconds: int = 3600
    ) -> None:
        self._backend = backend
        self.config = EventConfig(
            persist=persist,
            queue=queue,
            retry_backoff=retry_backoff,
            max_retries=max_retries,
            cooldown_seconds=cooldown_seconds
        )

    def on_quota_warning(self, threshold: float = 0.8) -> Callable:
        def decorator(func: Callable) -> Callable:
            event_name = f"quota_warning_{threshold}"
            if event_name not in self.handlers:
                self.handlers[event_name] = []
            self.handlers[event_name].append(func)
            return func
        return decorator

    def dispatch(self, event_name: str, payload: Dict[str, Any]) -> None:
        if self.config.persist and self._backend:
            if hasattr(self._backend, "push_event"):
                asyncio.create_task(
                    self._backend.push_event(self.config.queue, event_name, payload)
                )
                return
        
        self._process_memory_event(event_name, payload)

    def _process_memory_event(self, event_name: str, payload: Dict[str, Any], unique_id: Optional[str] = None) -> None:
        if event_name not in self.handlers:
            if unique_id and self._backend and hasattr(self._backend, "ack_event"):
                asyncio.create_task(self._backend.ack_event(unique_id))
            return
        
        # Throttling check
        throttle_key = f"{event_name}:{payload.get('target', 'unknown')}:{payload.get('plan_name', 'unknown')}"
        last_notified = self._notified.get(throttle_key, 0)
        if time.time() - last_notified < self.config.cooldown_seconds:
            logger.debug(f"Throttled event: {event_name} (cooldown active)")
            if unique_id and self._backend and hasattr(self._backend, "ack_event"):
                asyncio.create_task(self._backend.ack_event(unique_id))
            return
        
        # Mark as notified
        self._notified[throttle_key] = time.time()
        
        # Process with retry
        for handler in self.handlers[event_name]:
            asyncio.create_task(
                self._process_with_retry(handler, payload, event_name, unique_id)
            )

    async def _process_with_retry(
        self, 
        handler: Callable, 
        payload: Dict[str, Any], 
        event_name: str,
        unique_id: Optional[str] = None
    ) -> None:
        for attempt in range(self.config.max_retries):
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(**payload)
                else:
                    handler(**payload)
                    
                # Success - ACK if outbox event
                if unique_id and self._backend and hasattr(self._backend, "ack_event"):
                    await self._backend.ack_event(unique_id)
                return
            except Exception as e:
                logger.error(f"Handler {handler.__name__} attempt {attempt + 1} failed: {e}")
                
                if attempt == self.config.max_retries - 1:
                    await self._move_to_dlq(event_name, payload, str(e))
                    # NACK so it is removed from processing queue and moved to DLQ
                    if unique_id and self._backend and hasattr(self._backend, "nack_event"):
                        await self._backend.nack_event(unique_id, requeue=False)
                    return
                
                # Exponential backoff
                delay = 2 ** attempt
                await asyncio.sleep(delay)

    async def _move_to_dlq(self, event_name: str, payload: Dict[str, Any], reason: str) -> None:
        dlq_event_name = f"dlq:{event_name}"
        dlq_payload = {
            **payload,
            "original_event": event_name,
            "failed_at": time.time(),
            "failure_reason": reason
        }
        if self._backend and hasattr(self._backend, "push_event"):
            await self._backend.push_event("dlq:metered_events", dlq_event_name, dlq_payload)

    async def start_worker(self, shutdown_event: Optional[asyncio.Event] = None) -> None:
        if not self.config.persist or not self._backend or not hasattr(self._backend, "pop_event"):
            raise ValueError("Backend does not support outbox queues or persistence is disabled")
        
        self._shutdown_event = shutdown_event
        logger.info(f"Starting Event Worker on queue: {self.config.queue}")
        
        while shutdown_event is None or not shutdown_event.is_set():
            try:
                pop_result = await self._backend.pop_event(self.config.queue, timeout=30)
                if pop_result:
                    unique_id, data_str = pop_result
                    try:
                        data = json.loads(data_str)
                        self._process_memory_event(data["event"], data["payload"], unique_id=unique_id)
                    except Exception as e:
                        logger.error(f"Failed to decode event {unique_id}: {e}")
                        if hasattr(self._backend, "nack_event"):
                            await self._backend.nack_event(unique_id, requeue=False)
            except asyncio.CancelledError:
                logger.info("Worker shutting down...")
                break
            except Exception as e:
                logger.error(f"Worker error: {e}")
                await asyncio.sleep(1)
