from enum import Enum
from typing import Callable, Optional, Any, Union
from dataclasses import dataclass

class Strategy(str, Enum):
    TOKEN_BUCKET = "token_bucket"
    FIXED_WINDOW = "fixed_window"
    SLIDING_WINDOW = "sliding_window"
    LEAKY_BUCKET = "leaky_bucket"
    SLIDING_WINDOW_COUNTER = "sliding_window_counter"

class IdentifierType(str, Enum):
    API_KEY = "api_key"
    USER_ID = "user_id"
    IP_ADDRESS = "ip_address"
    CUSTOM_HEADER = "custom_header"
    CUSTOM_FUNCTION = "custom_function"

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
    identifier: Union[IdentifierType, Callable[[Any], str]] = IdentifierType.IP_ADDRESS
    header_name: Optional[str] = None
    cost: Union[Callable[[Any], int], int] = 1

@dataclass
class QuotaRule:
    plan_name: str
    limit: int
    reset_period: str
    reset_day: int = 1
    timezone: str = "UTC"
    identifier_type: IdentifierType = IdentifierType.USER_ID
    cost: Union[int, str] = 1

@dataclass
class QuotaConfig:
    plan_name: str
    identifier: Union[IdentifierType, Callable[[Any], str]] = IdentifierType.USER_ID
    cost: Union[Callable[[Any], int], int] = 1
