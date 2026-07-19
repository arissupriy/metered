# Welcome to Metered

**Production-grade rate limiting and quota tracking for Python web frameworks.**

`metered` is a modular, high-performance rate limiting library designed to unify short-term API abuse protection and long-term quota tracking (e.g., billing boundaries). 

## Why Metered?

1. **Framework Agnostic:** First-class support for FastAPI and Flask.
2. **Distributed Ready:** Start with `InMemoryBackend` in dev, scale out with atomic `RedisBackend` in production.
3. **Flexible Algorithms:** Choose from Token Bucket, Sliding Window, Fixed Window, or Leaky Bucket.
4. **Event Hooks:** React to quota thresholds instantly.

For full usage instructions, check out the API references.
