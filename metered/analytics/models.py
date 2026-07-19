from dataclasses import dataclass
from typing import Optional

@dataclass
class AnalyticsConfig:
    retention_days: int = 30
    anonymize_ip: bool = True
    granularity: str = "hourly" # or "daily"

@dataclass
class UsageSummary:
    target: str
    total_cost: int
    period_start: float
    period_end: float
