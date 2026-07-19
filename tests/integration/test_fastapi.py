import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from metered import Metered, Limit, Strategy
import metered.integrations.fastapi

app = FastAPI()
meter = Metered()

def get_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"

@app.get("/test")
@meter.apply(Limit(max_tokens=2, period_seconds=60, strategy=Strategy.FIXED_WINDOW, identifier=get_ip))
async def route(request: Request):
    return {"status": "ok"}

client = TestClient(app)

def test_fastapi_rate_limit():
    # 1st request ok
    r1 = client.get("/test")
    assert r1.status_code == 200
    
    # 2nd request ok
    r2 = client.get("/test")
    assert r2.status_code == 200
    
    # 3rd request blocked
    r3 = client.get("/test")
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers
