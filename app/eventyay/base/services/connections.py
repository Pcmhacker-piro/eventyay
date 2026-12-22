
import logging
import time

from django.conf import settings
from redis.exceptions import RedisError

from eventyay.core.utils.redis import aredis


logger = logging.getLogger(__name__)

_USER_CONNECTION_TTL = 90
_EVENT_ACTIVE_USERS_TTL = 120


def _user_connections_key(user_id):
    return f"connections.list.user:{user_id}"


def _event_active_users_key(event_id):
    return f"connections.event.users:{event_id}"


async def register_connection():
    async with aredis() as redis:
        tr = redis.pipeline(transaction=False)
        tr.hincrby(
            "connections",
            f"{settings.EVENTYAY_COMMIT}.{settings.EVENTYAY_ENVIRONMENT}",
            1,
        )
        tr.setex(
            f"connections:{settings.EVENTYAY_COMMIT}.{settings.EVENTYAY_ENVIRONMENT}",
            60,
            "exists",
        )
        await tr.execute()


async def unregister_connection():
    async with aredis() as redis:
        await redis.hincrby(
            "connections",
            f"{settings.EVENTYAY_COMMIT}.{settings.EVENTYAY_ENVIRONMENT}",
            -1,
        )


async def register_user_connection(user_id, channel_name, event_id=None):
    expires_at = time.time() + _USER_CONNECTION_TTL
    async with aredis() as redis:
        tr = redis.pipeline(transaction=False)
        user_key = _user_connections_key(user_id)
        tr.rpush(user_key, channel_name)
        tr.expire(user_key, _USER_CONNECTION_TTL)
        if event_id is not None:
            event_key = _event_active_users_key(event_id)
            tr.zadd(event_key, {str(user_id): expires_at})
            tr.expire(event_key, _EVENT_ACTIVE_USERS_TTL)
        await tr.execute()


async def unregister_user_connection(user_id, channel_name, event_id=None):
    async with aredis() as redis:
        user_key = _user_connections_key(user_id)
        await redis.lrem(user_key, 0, channel_name)
        if event_id is not None and await redis.llen(user_key) == 0:
            await redis.zrem(_event_active_users_key(event_id), str(user_id))


async def get_user_connection_count(user_id):
    async with aredis() as redis:
        count = await redis.llen(_user_connections_key(user_id))
        logger.debug("connections.list.user:%s count=%s", user_id, count)
        return count


async def get_users_online_status(user_ids):
    """Return ``{str(user_id): bool}`` for a batch of user IDs in one pipeline."""
    unique_ids = list(dict.fromkeys(str(uid) for uid in user_ids if uid is not None))
    if not unique_ids:
        return {}
    try:
        async with aredis() as redis:
            tr = redis.pipeline(transaction=False)
            for uid in unique_ids:
                tr.llen(_user_connections_key(uid))
            counts = await tr.execute()
        return {uid: bool(count and count > 0) for uid, count in zip(unique_ids, counts)}
    except (RedisError, OSError, AttributeError):
        logger.warning("Could not read user online status from Redis", exc_info=True)
        return {uid: False for uid in unique_ids}


async def get_event_active_user_ids(event_id):
    """Return the set of currently connected integer user IDs for an event."""
    if not event_id:
        return set()
    event_key = _event_active_users_key(event_id)
    now_ts = time.time()
    try:
        async with aredis() as redis:
            await redis.zremrangebyscore(event_key, "-inf", now_ts)
            raw_members = await redis.zrange(event_key, 0, -1)
            if not raw_members:
                return set()
            members = [
                m.decode() if isinstance(m, bytes) else str(m)
                for m in raw_members
            ]
            tr = redis.pipeline(transaction=False)
            for uid in members:
                tr.llen(_user_connections_key(uid))
            counts = await tr.execute()
            active_ids = set()
            stale_members = []
            for uid, count in zip(members, counts):
                if count and count > 0:
                    try:
                        active_ids.add(int(uid))
                    except (TypeError, ValueError):
                        stale_members.append(uid)
                else:
                    stale_members.append(uid)
            if stale_members:
                await redis.zrem(event_key, *stale_members)
            return active_ids
    except (RedisError, OSError, AttributeError):
        logger.warning("Could not read active users for event %s from Redis", event_id, exc_info=True)
        return set()


async def ping_connection(last_ping, user=None):
    n = time.time()
    if n - last_ping < 50:
        return last_ping
    async with aredis() as redis:
        tr = redis.pipeline(transaction=False)
        if user:
            tr.expire(_user_connections_key(user.id), _USER_CONNECTION_TTL)
            event_id = getattr(user, "event_id", None)
            if event_id is not None:
                event_key = _event_active_users_key(event_id)
                tr.zadd(event_key, {str(user.id): n + _USER_CONNECTION_TTL})
                tr.expire(event_key, _EVENT_ACTIVE_USERS_TTL)
        tr.setex(
            f"connections:{settings.EVENTYAY_COMMIT}.{settings.EVENTYAY_ENVIRONMENT}",
            60,
            "exists",
        )
        await tr.execute()
    return n


async def get_connections():
    async with aredis() as redis:
        conns = await redis.hgetall("connections")
        ret = {}
        for k, v in conns.items():
            if v == 0 or await redis.get(f"connections:{k.decode()}") != b"exists":
                await redis.hdel("connections", k)
            else:
                ret[k.decode()] = int(v.decode())
        return ret
