import time
import asyncio
from typing import Dict, Tuple
from metered.core.backends import BaseBackend
from metered.core.types import LimitResult, Strategy

class InMemoryBackend(BaseBackend):
    def __init__(self) -> None:
        self._fixed_window: Dict[str, Tuple[int, float]] = {}
        self._token_bucket: Dict[str, Tuple[float, float]] = {}
        self._sliding_window: Dict[str, list[float]] = {}
        self._leaky_bucket: Dict[str, Tuple[float, float]] = {}
        self._lock = asyncio.Lock()

    async def evaluate(self, key: str, max_tokens: int, period: float, cost: int, strategy: Strategy) -> LimitResult:
        async with self._lock:
            now = time.time()
            if strategy == Strategy.FIXED_WINDOW:
                return self._eval_fixed(key, max_tokens, period, cost, now)
            elif strategy == Strategy.TOKEN_BUCKET:
                return self._eval_token(key, max_tokens, period, cost, now)
            elif strategy == Strategy.SLIDING_WINDOW:
                return self._eval_sliding(key, max_tokens, period, cost, now)
            elif strategy == Strategy.LEAKY_BUCKET:
                return self._eval_leaky(key, max_tokens, period, cost, now)
            raise ValueError(f"Unknown strategy: {strategy}")
            
    def _eval_fixed(self, key: str, max_tokens: int, period: float, cost: int, now: float) -> LimitResult:
        state = self._fixed_window.get(key)
        
        if state is None or now - state[1] >= period:
            if cost > max_tokens:
                return LimitResult(False, max_tokens, now + period, period)
            self._fixed_window[key] = (cost, now)
            return LimitResult(True, max_tokens - cost, now + period, 0)
            
        used, window_start = state
        reset_at = window_start + period
        
        if used + cost > max_tokens:
            return LimitResult(False, max_tokens - used, reset_at, reset_at - now)
            
        self._fixed_window[key] = (used + cost, window_start)
        return LimitResult(True, max_tokens - (used + cost), reset_at, 0)

    def _eval_token(self, key: str, max_tokens: int, period: float, cost: int, now: float) -> LimitResult:
        state = self._token_bucket.get(key)
        rate = max_tokens / period
        
        if state is None:
            tokens, last_refill = float(max_tokens), now
        else:
            tokens, last_refill = state
            elapsed = now - last_refill
            tokens = min(float(max_tokens), tokens + elapsed * rate)
            
        if tokens >= cost:
            tokens -= cost
            self._token_bucket[key] = (tokens, now)
            return LimitResult(True, int(tokens), now + period, 0)
            
        retry_after = (cost - tokens) / rate
        return LimitResult(False, int(tokens), now + period, retry_after)

    def _eval_sliding(self, key: str, max_tokens: int, period: float, cost: int, now: float) -> LimitResult:
        window_start = now - period
        history = [ts for ts in self._sliding_window.get(key, []) if ts > window_start]
        
        if len(history) + cost > max_tokens:
            retry_after = history[0] + period - now if history else period
            return LimitResult(False, max_tokens - len(history), now + period, retry_after)
            
        history.extend([now] * cost)
        self._sliding_window[key] = history
        return LimitResult(True, max_tokens - len(history), now + period, 0)

    def _eval_leaky(self, key: str, max_tokens: int, period: float, cost: int, now: float) -> LimitResult:
        state = self._leaky_bucket.get(key)
        leak_rate = max_tokens / period
        
        if state is None:
            water, last_leak = 0.0, now
        else:
            water, last_leak = state
            elapsed = now - last_leak
            water = max(0.0, water - elapsed * leak_rate)
            
        if water + cost <= max_tokens:
            water += cost
            self._leaky_bucket[key] = (water, now)
            return LimitResult(True, int(max_tokens - water), now + period, 0)
            
        retry_after = (water + cost - max_tokens) / leak_rate
        return LimitResult(False, int(max_tokens - water), now + period, retry_after)
