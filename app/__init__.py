import logging
import traceback
from contextlib import asynccontextmanager
from pathlib import Path

import redis.asyncio as redis
from fastapi import APIRouter, FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi_limiter import FastAPILimiter

from app.dependencies.settings import get_settings

from .api.v1.routes.auth import router as auth_router
from .api.v1.routes.dashboard import router as dashboard_router
from .api.v1.routes.incidents import router as incidents_router
from .api.v1.routes.notifications import router as notifications_router
from .api.v1.routes.scheduled import router as scheduled_router
from .api.v1.routes.ssl import router as ssl_router
from .api.v1.routes.user import router as user_router
from .api.v1.routes.website import router as website_router

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def log_error_with_context(error: Exception, context: str = ""):
    """Log errors with full stack trace and context"""
    error_msg = f"ERROR in {context}: {type(error).__name__}: {str(error)}"
    logger.error(error_msg)
    logger.error(f"Stack trace:\n{traceback.format_exc()}")


async def init_limiter():
    """Initialize the FastAPI rate limiter with Redis, if Redis is configured"""
    redis_url = get_settings().redis_url
    if not redis_url:
        logger.warning("REDIS_URL is not set: rate limiting is switched off")
        return
    try:
        redis_instance = redis.from_url(redis_url)
        await FastAPILimiter.init(redis_instance)
        logger.info("Redis connection established for rate limiting")
    except Exception as e:
        logger.error(f"Failed to connect to Redis: {e}")
        raise


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🚀 Starting up...")
    try:
        await init_limiter()
        logger.info("✅ Rate limiter initialized")
        # May need to add other startup tasks here when needed
        # await init_database()
        # await init_background_tasks()

    except Exception as e:
        log_error_with_context(e, "startup/init_limiter")
        raise  # prevent the app from starting

    yield  # app runs

    # Shutdown
    logger.info("🛑 Shutting down...")

    try:
        logger.info("Closing FastAPI rate limiter...")
        # Shutdown tasks
        if FastAPILimiter.redis:
            await FastAPILimiter.close()
        # Add the cleanup tasks here when needed
        # await close_database()
        # await cleanup_background_tasks()
        logger.info("✅ Shutdown completed successfully")
    except Exception as e:
        log_error_with_context(e, "shutdown/rate_limiter")
        # no need to raise - app is shutting down anyway
        logger.warning("⚠️ Shutdown completed with errors (see above)")


WEB_DIR = Path(__file__).resolve().parent.parent / "web"

# The dashboard page may run only its own scripts and talk only to this
# server. Inline style attributes are allowed (the page sets colours per
# site); inline scripts are not, which is what stops injected HTML running.
PAGE_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; connect-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
# These keep FastAPI's own rules: the API docs load their scripts from a CDN.
NOT_THE_PAGE = ("/api/", "/docs", "/redoc", "/openapi.json")


def create_app(lifespan_manager) -> FastAPI:
    app = FastAPI(
        title="PulseCheck API",
        description="API for SSL certificate monitoring and website uptime checks",
        version="1.0.0",
        lifespan=lifespan_manager,
    )
    api_v1 = APIRouter(prefix="/api/v1")
    api_v1.include_router(ssl_router, tags=["ssl"])
    api_v1.include_router(website_router, tags=["websites"])
    api_v1.include_router(auth_router, tags=["auth"])
    api_v1.include_router(user_router, tags=["user"])
    api_v1.include_router(incidents_router)
    api_v1.include_router(dashboard_router)
    api_v1.include_router(notifications_router)
    api_v1.include_router(scheduled_router)

    app.include_router(api_v1)

    @app.middleware("http")
    async def secure_the_page(request: Request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith(NOT_THE_PAGE):
            response.headers.update(PAGE_SECURITY_HEADERS)
        return response

    # The dashboard page, at /. Mounted last, so every API route wins.
    if WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

    return app


app = create_app(lifespan)
