"""FastAPI application: app factory, the health endpoint and the webhook routes.

Run with `uvicorn app.main:create_app --factory`.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from app.api.webhooks import create_instagram_webhook_router
from app.config.auth import AuthSettings, get_auth_settings
from app.config.base import Settings, get_settings
from app.db.session import create_engine, create_session_factory
from app.ingestion.jobs import ArqJobQueue, create_arq_redis
from app.ingestion.service import IngestionService
from app.ingestion.session_state import RedisIngestionState
from app.logging_config import configure_logging
from app.signup.gate import SignupGate
from app.signup.state import SignupState

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    """Body returned by `GET /health`."""

    status: Literal["ok"]


async def health() -> HealthResponse:
    """Report that the API process is up and able to serve requests.

    This is a liveness check only. It does not contact Postgres or Redis.

    Returns:
        A response with `status` set to `"ok"`.
    """
    return HealthResponse(status="ok")


def create_app(
    settings: Settings | None = None, auth_settings: AuthSettings | None = None
) -> FastAPI:
    """Build the FastAPI application.

    Building it opens no connection. Postgres and Redis are first contacted by
    the first webhook, and their connections are closed when the app shuts down.

    Args:
        settings: Configuration to use. Defaults to the settings read from the
            environment.
        auth_settings: The signup gate's configuration. Defaults to the
            settings read from the environment.

    Returns:
        The configured application.

    Raises:
        pydantic.ValidationError: If some settings are not given and a
            required environment variable is missing or invalid.
    """
    app_settings = settings or get_settings()
    signup_settings = auth_settings or get_auth_settings()
    configure_logging(app_settings.log_level)

    engine = create_engine(str(app_settings.database_url))
    redis = create_arq_redis(str(app_settings.redis_url))
    sessions = create_session_factory(engine)
    job_queue = ArqJobQueue(redis)
    ingestion = IngestionService(
        session_factory=sessions,
        job_queue=job_queue,
        state=RedisIngestionState(
            redis, timedelta(seconds=app_settings.ingestion_state_ttl_seconds)
        ),
        collection_hint_window=timedelta(seconds=app_settings.collection_hint_window_seconds),
    )
    gate = SignupGate(sessions, SignupState(redis), job_queue, signup_settings)

    @asynccontextmanager
    async def close_connections_on_shutdown(_: FastAPI) -> AsyncIterator[None]:
        yield
        await redis.aclose(close_connection_pool=True)
        await engine.dispose()

    app = FastAPI(title="Savely", lifespan=close_connections_on_shutdown)
    app.add_api_route("/health", health, methods=["GET"])
    app.include_router(create_instagram_webhook_router(app_settings, ingestion, gate))

    logger.info(
        "app_created",
        extra={
            "log_level": app_settings.log_level,
            "signup_gate_enabled": signup_settings.signup_gate_enabled,
        },
    )
    return app
