# Metered ⏱️

**Production-grade rate limiting and quota tracking for Python web frameworks.**

`metered` is a modular, high-performance rate limiting library designed to unify short-term API abuse protection and long-term quota tracking (e.g., billing boundaries). It currently supports **FastAPI** and **Flask**, and can run seamlessly in memory or backed by **Redis Lua scripts** for distributed atomicity.

## Installation

Install via pip, picking the extras you need:

```bash
# Minimal (InMemory only)
pip install metered

# For FastAPI with Redis support
pip install metered[fastapi,redis]

# For Flask
pip install metered[flask]
```

## Quickstart

### FastAPI Example

```python
from fastapi import FastAPI, Request
from metered import Metered, Limit, Strategy

app = FastAPI()
meter = Metered() # Uses InMemoryBackend by default

# Strategy for identifying users
def get_client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"

@app.get("/api/data")
@meter.apply(
    Limit(
        max_tokens=10, 
        period_seconds=60, 
        strategy=Strategy.FIXED_WINDOW, 
        identifier=get_client_ip
    )
)
async def get_data(request: Request):
    return {"message": "Success"}
```

### Flask Example

```python
from flask import Flask, request
from metered import Metered, Limit, Strategy
import metered.integrations.flask  # activates monkey patch

app = Flask(__name__)
meter = Metered()

def get_client_ip(req) -> str:
    return req.remote_addr or "unknown"

@app.route("/api/data")
@meter.apply_flask(
    Limit(
        max_tokens=10, 
        period_seconds=60, 
        strategy=Strategy.FIXED_WINDOW, 
        identifier=get_client_ip
    )
)
async def get_data():
    return {"message": "Success"}
```

## Supported Algorithms

1. `Strategy.FIXED_WINDOW`: Drops requests that exceed the limit within a rigid time window.
2. `Strategy.TOKEN_BUCKET`: Refills tokens continuously over time.
3. `Strategy.SLIDING_WINDOW`: Tracks exact request timestamps, providing smooth cut-offs.
4. `Strategy.LEAKY_BUCKET`: Drains the bucket at a constant rate, smoothing out bursts.

## Using Redis Backend

For multi-server distributed setups, you must use Redis to avoid race conditions. `metered` uses atomic Lua scripts to guarantee consistency.

```python
import redis.asyncio as redis
from metered import Metered, RedisBackend

redis_client = redis.Redis(host='localhost', port=6379, db=0)
backend = RedisBackend(redis_client)
meter = Metered(backend=backend)
```

## Event Hooks (Beta)

You can trigger webhooks or async background tasks when quotas reach certain thresholds:

```python
@meter.events.on_quota_warning(threshold=0.8)
async def notify_billing(user_id: str):
    await email_client.send_warning(user_id)
```
