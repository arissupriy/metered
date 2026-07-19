# Migrating from fastapi-limiter to metered

If you are currently using `fastapi-limiter` for your FastAPI application, upgrading to `metered` provides several advantages:
- Built-in billing/quota tracking (separated from ephemeral rate limits)
- Robust timezone-aware quota resets
- Analytics and usage tracking ready
- Event hooks (e.g. `on_quota_warning`) for sending webhooks or emails

## 1. Initialization

**fastapi-limiter:**
```python
import redis.asyncio as redis
from fastapi_limiter import FastAPILimiter

@app.on_event("startup")
async def startup():
    redis_client = redis.from_url("redis://localhost", encoding="utf-8", decode_responses=True)
    await FastAPILimiter.init(redis_client)
```

**metered:**
```python
from metered import Metered, RedisBackend
from redis.asyncio import Redis

redis_client = Redis.from_url("redis://localhost:6379", decode_responses=True)
meter = Metered(backend=RedisBackend(redis_client))
```

## 2. Route Decorators

**fastapi-limiter:**
```python
from fastapi_limiter.depends import RateLimiter
from fastapi import Depends

@app.get("/", dependencies=[Depends(RateLimiter(times=2, seconds=5))])
async def index():
    return {"msg": "Hello World"}
```

**metered:**
```python
from metered import Limit

def get_ip(request):
    return request.client.host

@app.get("/")
@meter.apply(Limit(max_tokens=2, period_seconds=5, identifier=get_ip))
async def index():
    return {"msg": "Hello World"}
```

## 3. Adding Quotas (metered exclusive)

Unlike `fastapi-limiter`, `metered` allows you to stack a long-term billing Quota directly on top of your short-term rate limit:

```python
from metered import Quota

@app.get("/")
@meter.apply(
    Limit(max_tokens=2, period_seconds=5, identifier=get_ip),
    Quota(plan_name="premium", identifier=get_ip)
)
async def index():
    return {"msg": "Hello World"}
```
