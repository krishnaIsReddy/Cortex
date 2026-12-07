import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from src.api.deps.config import settings
from src.api.routes.alerts import router as alerts_router
from src.api.routes.auth import router as auth_router
from src.api.routes.repos import router as repos_router
from src.api.routes.risk import router as risk_router
from src.api.routes.summary import router as summary_router
from src.api.routes.trend import router as trend_router
from src.services.scheduling.scheduler import build_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start the nightly re-analysis with the app, and stop it on shutdown."""
    scheduler = None
    if settings.reanalyze_enabled:
        scheduler = build_scheduler(settings.reanalyze_schedule)
        scheduler.start()
        logging.getLogger(__name__).info(
            "Nightly re-analysis scheduled: %s (UTC)", settings.reanalyze_schedule
        )
    yield
    if scheduler is not None:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Cortex", lifespan=lifespan)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret_key,
    session_cookie="cortex_session",
    max_age=60 * 60 * 24 * 7,
    same_site="lax",
    https_only=False,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(repos_router)
app.include_router(auth_router)
app.include_router(risk_router)
app.include_router(summary_router)
app.include_router(trend_router)
app.include_router(alerts_router)
