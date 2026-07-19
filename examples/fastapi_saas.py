import asyncio
from fastapi import FastAPI, Request
from metered import Metered, Limit, Quota, Strategy, IdentifierType, RedisBackend
import metered.integrations.fastapi # triggers monkey patch
from redis.asyncio import Redis

app = FastAPI()

# Setup Redis Backend
redis_client = Redis.from_url("redis://localhost:6379", decode_responses=True)
redis_backend = RedisBackend(redis_client)

# Initialize Metered
meter = Metered(
    backend=redis_backend, 
    quota_backend=redis_backend
)

# Extract user identifier (e.g. from API key)
def get_user_id(request: Request) -> str:
    return request.headers.get("x-api-key", "default_user")

# Apply short-term rate limits + long-term quotas
@app.get("/premium-data")
@meter.apply(
    Limit(max_tokens=10, period_seconds=1, strategy=Strategy.LEAKY_BUCKET, identifier=get_user_id),
    Quota(plan_name="pro", identifier=get_user_id)
)
async def get_data(request: Request):
    return {"data": "This is premium content!"}

@app.on_event("startup")
async def on_startup():
    # Configure Quota plan
    await meter.quotas.set_plan(
        target="default_user",
        plan_name="pro",
        limit=100000,
        reset_period="monthly",
        identifier_type=IdentifierType.API_KEY
    )
    
    # Configure persistent event outbox
    meter.events.configure(backend=redis_backend, persist=True, queue="metered_events")
    
    # Start the background worker for processing events
    asyncio.create_task(meter.events.start_worker())

@meter.events.on_quota_warning(threshold=0.8)
async def handle_quota_warning(target: str, plan_name: str, usage_ratio: float, remaining: int):
    print(f"[!] User {target} has used {usage_ratio*100}% of plan {plan_name}. {remaining} remaining.")
