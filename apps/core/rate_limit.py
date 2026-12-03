import hashlib
from django.core.cache import cache


def rate_limit_key(scope, *identifiers):
    value = '\0'.join(str(identifier) for identifier in identifiers)
    digest = hashlib.sha256(value.encode('utf-8')).hexdigest()
    return f'imovexa:rate-limit:{scope}:{digest}'


def is_rate_limited(key, limit):
    return cache.get(key, 0) >= limit


def reset_rate_limit(key):
    cache.delete(key)


def record_rate_limit_attempt(key, window_seconds):
    if not cache.add(key, 1, timeout=window_seconds):
        try:
            cache.incr(key)
        except ValueError:
            cache.add(key, 1, timeout=window_seconds)
