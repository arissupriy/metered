from typing import Optional
from metered.core.backends import BaseBackend
from metered.backends.memory import InMemoryBackend
from metered.hooks.events import EventDispatcher

class Metered:
    def __init__(self, backend: Optional[BaseBackend] = None) -> None:
        self.backend = backend or InMemoryBackend()
        self.events = EventDispatcher()
