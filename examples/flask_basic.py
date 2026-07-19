from flask import Flask, jsonify, request
from metered import Metered, Strategy
from metered.backends.memory import InMemoryBackend

app = Flask(__name__)

# Simple in-memory backend, perfect for single-instance apps or testing
meter = Metered(backend=InMemoryBackend())

def get_client_ip(req):
    return req.remote_addr or "127.0.0.1"

# Scenario 1: Standard API Endpoint Rate Limiting
# Limits to 5 requests per 10 seconds per IP
@app.route("/api/data", methods=["GET"])
@meter.limit(max_tokens=5, period=10, strategy=Strategy.FIXED_WINDOW, identifier=get_client_ip)
def get_data():
    return jsonify({"data": "Here is your data!"})

# Scenario 2: Stricter limits for login/auth to prevent brute force
@app.route("/auth/login", methods=["POST"])
@meter.limit(max_tokens=3, period=60, strategy=Strategy.SLIDING_WINDOW, identifier=get_client_ip)
def login():
    return jsonify({"message": "Login successful!"})

if __name__ == "__main__":
    app.run(port=5000)
