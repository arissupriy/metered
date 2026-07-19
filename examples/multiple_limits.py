from fastapi import FastAPI, Request
from metered import Metered, Limit, Strategy
from metered.backends.memory import InMemoryBackend
import metered.integrations.fastapi

app = FastAPI()
meter = Metered(backend=InMemoryBackend())

def get_ip(req: Request):
    return req.client.host if req.client else "127.0.0.1"

# You can stack multiple Limits to create complex rate-limiting rules.
# For example, a public API might allow:
# - Burst: 10 requests per second
# - Sustained: 100 requests per minute
# - Daily Cap: 5000 requests per day (You can also use Quota for this, but Limit works for IP-based ephemeral caps)

@app.get("/public/search")
@meter.apply(
    Limit(max_tokens=10, period_seconds=1, strategy=Strategy.SLIDING_WINDOW, identifier=get_ip),
    Limit(max_tokens=100, period_seconds=60, strategy=Strategy.SLIDING_WINDOW, identifier=get_ip),
    Limit(max_tokens=5000, period_seconds=86400, strategy=Strategy.FIXED_WINDOW, identifier=get_ip)
)
async def search_api(request: Request, q: str):
    return {"results": [f"Result 1 for {q}", f"Result 2 for {q}"]}
