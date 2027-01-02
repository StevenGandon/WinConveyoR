from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from api.core.config import get_settings

settings = get_settings()

limiter = Limiter(key_func=get_remote_address, default_limits=[settings.RATE_LIMIT])

def rate_limit_handler(request, exc: RateLimitExceeded):
    return JSONResponse({"detail": "Too many requests, try again in a minute"}, status_code=429)
