from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.core.config import get_settings
from api.core.rate_limiter import limiter, rate_limit_handler
from api.db.base import Base
from api.db.session import engine
from api.src import api_router

settings = get_settings()

@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title=settings.PROJECT_NAME, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    # the installed graphical interface has no web address of its own; accounts use a bearer
    # token that the client sends itself, never a cookie, so any page may call the hub
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.state.limiter = limiter
app.add_exception_handler(429, rate_limit_handler)
app.include_router(api_router, prefix=settings.API_ROOT)
