import os
from locust import HttpUser, task, between

# Make sure to run the FastAPI test server before running this benchmark:
# uvicorn examples.fastapi_saas:app --port 8000
class MeteredUser(HttpUser):
    # Wait between 10ms and 100ms between tasks to simulate high concurrency
    wait_time = between(0.01, 0.1)

    @task
    def access_premium_endpoint(self):
        # We simulate passing a mock API key
        headers = {"x-api-key": f"user_bench_{os.getpid()}"}
        
        # Test normal endpoint
        with self.client.get("/premium-data", headers=headers, catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            elif response.status_code == 429:
                # 429 is an expected response from rate limiting, we can mark it as success for benchmark purposes
                # or keep it as failure if we want to measure purely allowed throughput.
                response.success()
            else:
                response.failure(f"Unexpected status code: {response.status_code}")
