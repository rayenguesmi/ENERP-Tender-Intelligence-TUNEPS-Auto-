import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic.networks import EmailStr
from sqlmodel import select

from app.api.deps import SessionDep, get_current_active_superuser
from app.core.config import settings
from app.models import Message
from app.schemas import HealthCheckDetailed
from app.utils import generate_test_email, send_email

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/utils", tags=["utils"])


@router.post(
    "/test-email/",
    dependencies=[Depends(get_current_active_superuser)],
    status_code=201,
)
def test_email(email_to: EmailStr) -> Message:
    """
    Test emails (development mode only).
    """
    if settings.FASTAPI_ENV != "development":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Test email endpoint is only available in development mode",
        )
    email_data = generate_test_email(email_to=email_to)
    send_email(
        email_to=email_to,
        subject=email_data.subject,
        html_content=email_data.html_content,
    )
    return Message(message="Test email sent")


@router.get("/health-check/")
async def health_check() -> bool:
    return True


@router.get("/health-check/detailed/", response_model=HealthCheckDetailed)
def health_check_detailed(session: SessionDep) -> HealthCheckDetailed:
    """
    Detailed health check verifying database connectivity.
    """
    db_status = "ok"
    try:
        session.exec(select(1)).one()
    except Exception as exc:
        logger.exception("Database health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from exc

    return HealthCheckDetailed(
        status="ok",
        database=db_status,
        project_name=settings.PROJECT_NAME,
        version=settings.APP_VERSION,
        environment=settings.FASTAPI_ENV or "production",
        timestamp=datetime.now(UTC),
    )
