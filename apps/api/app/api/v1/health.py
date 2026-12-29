from fastapi import APIRouter, Request

from app.schemas.errors import ErrorResponse
from app.schemas.health import HealthResponse
from app.services.health import check_ready

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live() -> HealthResponse:
    """The process is up."""
    return HealthResponse()


@router.get("/ready", responses={503: {"model": ErrorResponse}})
async def ready(request: Request) -> HealthResponse:
    """The database is reachable."""
    await check_ready(request.app.state.engine)
    return HealthResponse()
