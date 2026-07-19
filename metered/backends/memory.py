import time
import asyncio
from typing import Dict, List, Tuple, Optional
from collections import defaultdict
from metered.core.backends import BaseBackend
from metered.core.types import LimitResult, Strategy

class InMemoryBackend(BaseBackend):
    """In-memory backend with per-key locking and auto-cleanup."""
    
    def __init__(self, cleanup_interval: float = 300.0) -> None:
        self._fixed_window: Dict[str, Tuple[int, float]] = {}
        self._token_bucket: Dict[str, Tuple[float, float]] = {}
        self._sliding_window: Dict[str, List[float]] = {}
        self._leaky_bucket: Dict[str, Tuple[float, float]] = {}
        # Sliding Window Counter: (prev_count, curr_count, window_start)
        self._sliding_window_counter: Dict[str, Tuple[int, int, float]] = {}
        self._locks: Dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._plans_cache: Dict[str, Dict[str, dict]] = defaultdict(dict)
        self._cleanup_interval = cleanup_interval
        self._last_cleanup = time.time()
    
    async def evaluate(
        self,
        key: str,
        max_tokens: int,
        period: float,
        cost: int,
        strategy: Strategy
    ) -> LimitResult:
        if cost <= 0:
            raise ValueError(f"Cost must be positive, got {cost}")
        
        lock = self._locks[key]
        async with lock:
            try:
                # Periodic cleanup
                now = time.time()
                if now - self._last_cleanup > self._cleanup_interval:
                    self._cleanup_expired(now)
                    self._last_cleanup = now
                
                if strategy == Strategy.FIXED_WINDOW:
                    return self._eval_fixed(key, max_tokens, period, cost, now)
                elif strategy == Strategy.TOKEN_BUCKET:
                    return self._eval_token(key, max_tokens, period, cost, now)
                elif strategy == Strategy.SLIDING_WINDOW:
                    return self._eval_sliding(key, max_tokens, period, cost, now)
                elif strategy == Strategy.LEAKY_BUCKET:
                    return self._eval_leaky(key, max_tokens, period, cost, now)
                elif strategy == Strategy.SLIDING_WINDOW_COUNTER:
                    return self._eval_sliding_counter(key, max_tokens, period, cost, now)
                raise ValueError(f"Unknown strategy: {strategy}")
            finally:
                # Prevent lock buildup
                if len(self._locks) > 10000:
                    self._locks = defaultdict(
                        asyncio.Lock,
                        {k: v for k, v in self._locks.items() 
                         if k in self._fixed_window or k in self._token_bucket}
                    )
    
    def _eval_fixed(
        self, key: str, max_tokens: int, period: float, cost: int, now: float
    ) -> LimitResult:
        state = self._fixed_window.get(key)
        
        if state is None or now - state[1] >= period:
            if cost > max_tokens:
                return LimitResult(False, 0, now + period, period)
            self._fixed_window[key] = (cost, now)
            return LimitResult(True, max_tokens - cost, now + period, 0.0)
            
        used, window_start = state
        reset_at = window_start + period
        
        if used + cost > max_tokens:
            return LimitResult(False, max_tokens - used, reset_at, max(0, reset_at - now))
            
        self._fixed_window[key] = (used + cost, window_start)
        return LimitResult(True, max_tokens - (used + cost), reset_at, 0.0)

    def _eval_token(
        self, key: str, max_tokens: int, period: float, cost: int, now: float
    ) -> LimitResult:
        state = self._token_bucket.get(key)
        rate = max_tokens / period
        
        if state is None:
            tokens, last_refill = float(max_tokens), now
        else:
            tokens, last_refill = state
            elapsed = now - last_refill
            if elapsed < 0:
                elapsed = 0  # Clock skew protection
            tokens = min(float(max_tokens), tokens + elapsed * rate)
            
        if tokens >= cost:
            tokens -= cost
            self._token_bucket[key] = (tokens, now)
            return LimitResult(True, int(tokens), now + period, 0.0)
            
        retry_after = (cost - tokens) / rate
        return LimitResult(False, int(tokens), now + period, retry_after)

    def _eval_sliding(
        self, key: str, max_tokens: int, period: float, cost: int, now: float
    ) -> LimitResult:
        window_start = now - period
        history = [ts for ts in self._sliding_window.get(key, []) if ts > window_start]
        
        if len(history) + cost > max_tokens:
            retry_after = max(0, (history[0] + period - now) if history else period)
            return LimitResult(False, max_tokens - len(history), now + period, retry_after)
            
        history.extend([now] * cost)
        self._sliding_window[key] = history
        return LimitResult(True, max_tokens - len(history), now + period, 0.0)

    def _eval_leaky(
        self, key: str, max_tokens: int, period: float, cost: int, now: float
    ) -> LimitResult:
        state = self._leaky_bucket.get(key)
        leak_rate = max_tokens / period
        
        if state is None:
            water, last_leak = 0.0, now
        else:
            water, last_leak = state
            elapsed = now - last_leak
            if elapsed < 0:
                elapsed = 0  # Clock skew protection
            water = max(0.0, water - elapsed * leak_rate)
            
        if water + cost <= max_tokens:
            water += cost
            self._leaky_bucket[key] = (water, now)
            return LimitResult(True, int(max_tokens - water), now + period, 0.0)
            
        retry_after = (water + cost - max_tokens) / leak_rate
        return LimitResult(False, int(max_tokens - water), now + period, retry_after)
    
    def _eval_sliding_counter(
        self, key: str, max_tokens: int, period: float, cost: int, now: float
    ) -> LimitResult:
        """Sliding Window Counter: interpolates previous + current window counts.
        
        Approximation formula:
            estimated_count = prev_count * (1 - elapsed/period) + curr_count
        Memory: O(1) per key (2 integers + 1 float).
        """
        state = self._sliding_window_counter.get(key)
        
        if state is None:
            prev_count, curr_count, window_start = 0, 0, now
        else:
            prev_count, curr_count, window_start = state
            elapsed = now - window_start
            if elapsed < 0:
                elapsed = 0  # Clock skew protection
            if elapsed >= period:
                # Roll the window forward
                periods_elapsed = int(elapsed / period)
                if periods_elapsed >= 2:
                    prev_count, curr_count = 0, 0
                else:
                    prev_count = curr_count
                    curr_count = 0
                window_start = window_start + periods_elapsed * period
        
        elapsed_in_window = now - window_start
        weight = 1.0 - (elapsed_in_window / period)
        estimated = int(prev_count * weight) + curr_count
        
        reset_at = window_start + period
        if estimated + cost > max_tokens:
            retry_after = max(0.0, reset_at - now)
            return LimitResult(False, max(0, max_tokens - estimated), reset_at, retry_after)
        
        curr_count += cost
        self._sliding_window_counter[key] = (prev_count, curr_count, window_start)
        return LimitResult(True, max_tokens - (estimated + cost), reset_at, 0.0)

    def _cleanup_expired(self, now: float) -> None:
        """Remove stale data to prevent memory leaks."""
        max_period = 3600.0
        
        self._fixed_window = {
            k: v for k, v in self._fixed_window.items()
            if now - v[1] < max_period
        }
        self._token_bucket = {
            k: v for k, v in self._token_bucket.items()
            if now - v[1] < max_period
        }
        self._leaky_bucket = {
            k: v for k, v in self._leaky_bucket.items()
            if now - v[1] < max_period
        }
        self._sliding_window_counter = {
            k: v for k, v in self._sliding_window_counter.items()
            if now - v[2] < max_period
        }
        
        window_start = now - max_period
        for key in list(self._sliding_window.keys()):
            self._sliding_window[key] = [
                ts for ts in self._sliding_window[key] if ts > window_start
            ]
            if not self._sliding_window[key]:
                del self._sliding_window[key]

    async def push_plan(self, target: str, plan_name: str, limit: int, reset_period: str, identifier_type: str, reset_day: int, timezone: str) -> None:
        self._plans_cache[target][plan_name] = {
            "limit": limit,
            "reset_period": reset_period,
            "identifier_type": identifier_type,
            "reset_day": reset_day,
            "timezone": timezone
        }

    async def pull_plan(self, target: str, plan_name: str) -> Optional[dict]:
        return self._plans_cache.get(target, {}).get(plan_name)
