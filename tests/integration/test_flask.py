import pytest
from flask import Flask, request
from metered import Metered, Limit, Strategy
import metered.integrations.flask

app = Flask(__name__)
meter = Metered()

def get_ip(req) -> str:
    return req.remote_addr or "unknown"

@app.route("/test")
@meter.apply_flask(Limit(max_tokens=2, period_seconds=60, strategy=Strategy.FIXED_WINDOW, identifier=get_ip))
async def route():
    return {"status": "ok"}

@pytest.fixture
def client():
    with app.test_client() as client:
        yield client

def test_flask_rate_limit(client):
    # 1st request ok
    r1 = client.get("/test")
    assert r1.status_code == 200
    
    # 2nd request ok
    r2 = client.get("/test")
    assert r2.status_code == 200
    
    # 3rd request blocked
    r3 = client.get("/test")
    assert r3.status_code == 429
