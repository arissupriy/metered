from fastapi import FastAPI, Request
from metered import Metered, Limit, Quota, IdentifierType, RedisBackend, Strategy
import metered.integrations.fastapi
from redis.asyncio import Redis

app = FastAPI()
redis_client = Redis.from_url("redis://localhost:6379", decode_responses=True)
meter = Metered(backend=RedisBackend(redis_client))

def get_api_key(req: Request) -> str:
    return req.headers.get("Authorization", "").replace("Bearer ", "") or "anonymous"

# Dynamic Cost Function:
# Instead of 1 request = 1 token, we calculate tokens based on request data.
# This is ideal for LLM wrappers (OpenAI, Anthropic) where cost is per-token.
async def calculate_llm_cost(req: Request) -> int:
    try:
        body = await req.json()
        prompt = body.get("prompt", "")
        # Dummy token calculation: 1 word = 1.3 tokens
        return max(1, int(len(prompt.split()) * 1.3))
    except:
        return 1

@app.on_event("startup")
async def startup():
    # Set up user quota: 10,000 AI tokens per month
    await meter.quotas.set_plan("my_user_key", "llm_basic", 10000, "monthly", IdentifierType.API_KEY)

# Stacking Rules:
# 1. Rate Limit: Max 500 AI tokens per minute (burst protection)
# 2. Quota: Max 10,000 AI tokens per month (billing boundary)
@app.post("/v1/completions")
@meter.apply(
    Limit(max_tokens=500, period_seconds=60, strategy=Strategy.TOKEN_BUCKET, identifier=get_api_key, cost=calculate_llm_cost),
    Quota(plan_name="llm_basic", identifier=get_api_key, cost=calculate_llm_cost)
)
async def generate_text(request: Request):
    # If the request makes it here, they have enough tokens/quota
    return {"generated_text": "This is a dummy AI response."}
