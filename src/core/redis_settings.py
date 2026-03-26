from redis.asyncio import Redis

from core.settings import settings

redis: Redis | None = None


async def init_redis() -> None:
    global redis
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    await redis.ping()


async def close_redis() -> None:
    global redis
    if redis is not None:
        await redis.close()
        redis = None


def get_redis() -> Redis:
    assert redis is not None, "Redis is not initialized"
    return redis
