import asyncio
from metered import Metered, RedisBackend
from redis.asyncio import Redis
import httpx

async def send_slack_webhook(message: str):
    # This is a dummy webhook URL, replace with your actual URL
    webhook_url = "https://example.com/slack-webhook"
    try:
        async with httpx.AsyncClient() as client:
            await client.post(webhook_url, json={"text": message})
    except Exception as e:
        print(f"Failed to send webhook: {e}")

async def main():
    redis_client = Redis.from_url("redis://localhost:6379", decode_responses=True)
    meter = Metered(backend=RedisBackend(redis_client))
    
    # 1. Configure the event dispatcher to connect to the Redis Outbox
    # Ensure this matches the queue name used in your main API (e.g. FastAPI/Flask)
    meter.events.configure(backend=meter.backend, persist=True, queue="metered_events")
    
    # 2. Register a handler for the 90% quota warning
    @meter.events.on_quota_warning(threshold=0.9)
    async def handle_quota_90_percent(target: str, plan_name: str, usage_ratio: float, remaining: int):
        message = f"🚨 *QUOTA WARNING*: User `{target}` on plan `{plan_name}` has consumed {usage_ratio*100:.1f}% of their quota! Only {remaining} requests left."
        print(message)
        await send_slack_webhook(message)

    # 3. Register a handler for 100% quota exhaustion
    @meter.events.on_quota_warning(threshold=1.0)
    async def handle_quota_exhausted(target: str, plan_name: str, usage_ratio: float, remaining: int):
        message = f"🛑 *QUOTA EXHAUSTED*: User `{target}` has fully consumed their `{plan_name}` quota."
        print(message)
        await send_slack_webhook(message)
        
    print("Starting Metered Webhook Event Worker...")
    
    # 4. Start the blocking worker loop. 
    # This will continuously pop events from Redis and trigger the handlers above.
    await meter.events.start_worker()

if __name__ == "__main__":
    asyncio.run(main())
