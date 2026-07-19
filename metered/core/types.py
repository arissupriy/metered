from enum import Enum
from typing import Callable, Optional, Any, Union
from dataclasses import dataclass

class Strategy(str, Enum):
    TOKEN_BUCKET = "token_bucket"
    FIXED_WINDOW = "fixed_window"
    SLIDING_WINDOW = "sliding_window"
    LEAKY_BUCKET = "leaky_bucket"

@dataclass
class LimitResult:
    allowed: bool
    remaining: int
    reset_at: float
    retry_after: float

@dataclass
class Limit:
    max_tokens: int
    period_seconds: float
    strategy: Strategy
    identifier: Callable[[Any], str]
    cost: Union[Callable[[Any], int], int] = 1
