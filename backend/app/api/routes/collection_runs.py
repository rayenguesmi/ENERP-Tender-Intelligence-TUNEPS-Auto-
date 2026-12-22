import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlmodel import Session, col, func, select

from app.api.deps import CurrentUser, SessionDep, require_roles
from app.collectors.tuneps import TunepsCollector
from app.core.config import settings
from app.core.db import engine
from app.models import CollectionRun, CollectionRunStatus, NoticeType, RoleName
from app.schemas import (
    CollectionRunPublic,
    CollectionRunsPublic,
    CollectionRunTendersPublic,
)
from app.services.collection_run_service import (
    CollectionRunAlreadyRunningError,
    CollectionRunService,
)
from app.services.search_profile_service import SearchProfileService
from app.services.tender_service import TenderService

router = APIRouter(prefix="/collection-runs", tags=["collection-runs"])


def _run_tuneps_in_background(
    run_id: uuid.UUID,
    user_id: str,
    search_profile_id: uuid.UUID | None,
    notice_type: str = NoticeType.TENDER.value,
) -> None:
    with Session(engine) as bg_session:
        TunepsCollector(bg_session).collect(
            initiated_by_user_id=user_id,
            search_profile_id=search_profile_id,
            existing_run_id=run_id,
            notice_type=notice_type,
        )


def _run_tuneps_all_in_background(
    run_id: uuid.UUID,
    user_id: str,
    search_profile_id: uuid.UUID | None,
) -> None:
    with Session(engine) as bg_session:
        TunepsCollector(bg_session).collect_all(
            initiated_by_user_id=user_id,
            search_profile_id=search_profile_id,
            tender_run_id=run_id,
        )


@router.post("/tuneps", response_model=CollectionRunPublic)
def trigger_tuneps_collection(
    *,
    session: SessionDep,
    background_tasks: BackgroundTasks,
    current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
    search_profile_id: uuid.UUID | None = Query(default=None),
    dry_run: bool = Query(default=False),
) -> CollectionRunPublic:
    """Trigger an incremental TUNEPS collection run (non-blocking background task)."""
    if not settings.TUNEPS_COLLECTOR_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Le collecteur TUNEPS est désactivé (TUNEPS_COLLECTOR_ENABLED=false)",
        )

    if search_profile_id is not None:
        SearchProfileService(session).get_profile(search_profile_id)

    if dry_run:
        run = TunepsCollector(session).collect(
            initiated_by_user_id=str(current_user.id),
            search_profile_id=search_profile_id,
            dry_run=True,
        )
        return CollectionRunPublic.model_validate(run)

    run_service = CollectionRunService(session)
    if run_service.get_running_for_source("tuneps") is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une collecte TUNEPS est déjà en cours d'exécution",
        )

    try:
        run = run_service.start_run(
            source_name="tuneps",
            details={"initiated_by": str(current_user.id)},
        )
    except CollectionRunAlreadyRunningError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une collecte TUNEPS est déjà en cours d'exécution",
        ) from exc

    background_tasks.add_task(
        _run_tuneps_in_background,
        run.id,
        str(current_user.id),
        search_profile_id,
    )
    return CollectionRunPublic.model_validate(run)


@router.post("/tuneps-consultations", response_model=CollectionRunPublic)
def trigger_tuneps_consultations_collection(
    *,
    session: SessionDep,
    background_tasks: BackgroundTasks,
    current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
    search_profile_id: uuid.UUID | None = Query(default=None),
) -> CollectionRunPublic:
    """Trigger an incremental TUNEPS consultations collection run (non-blocking)."""
    if not settings.TUNEPS_COLLECTOR_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Le collecteur TUNEPS est désactivé (TUNEPS_COLLECTOR_ENABLED=false)",
        )

    if search_profile_id is not None:
        SearchProfileService(session).get_profile(search_profile_id)

    run_service = CollectionRunService(session)
    if run_service.get_running_for_source("tuneps") is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une collecte TUNEPS est déjà en cours d'exécution",
        )

    try:
        run = run_service.start_run(
            source_name="tuneps",
            details={
                "initiated_by": str(current_user.id),
                "notice_type": NoticeType.CONSULTATION.value,
            },
        )
    except CollectionRunAlreadyRunningError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une collecte TUNEPS est déjà en cours d'exécution",
        ) from exc

    background_tasks.add_task(
        _run_tuneps_in_background,
        run.id,
        str(current_user.id),
        search_profile_id,
        NoticeType.CONSULTATION.value,
    )
    return CollectionRunPublic.model_validate(run)


@router.post("/tuneps-all", response_model=CollectionRunPublic)
def trigger_tuneps_all_collection(
    *,
    session: SessionDep,
    background_tasks: BackgroundTasks,
    current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
    search_profile_id: uuid.UUID | None = Query(default=None),
) -> CollectionRunPublic:
    """Trigger sequential TUNEPS tenders then consultations collection (non-blocking)."""
    if not settings.TUNEPS_COLLECTOR_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Le collecteur TUNEPS est désactivé (TUNEPS_COLLECTOR_ENABLED=false)",
        )

    if search_profile_id is not None:
        SearchProfileService(session).get_profile(search_profile_id)

    run_service = CollectionRunService(session)
    if run_service.get_running_for_source("tuneps") is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une collecte TUNEPS est déjà en cours d'exécution",
        )

    try:
        run = run_service.start_run(
            source_name="tuneps",
            details={
                "initiated_by": str(current_user.id),
                "notice_type": NoticeType.TENDER.value,
                "collect_all": True,
            },
        )
    except CollectionRunAlreadyRunningError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une collecte TUNEPS est déjà en cours d'exécution",
        ) from exc

    background_tasks.add_task(
        _run_tuneps_all_in_background,
        run.id,
        str(current_user.id),
        search_profile_id,
    )
    return CollectionRunPublic.model_validate(run)


@router.get("/", response_model=CollectionRunsPublic)
def list_collection_runs(
    *,
    session: SessionDep,
    _current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR)),
    ],
    source_name: str | None = Query(default=None, max_length=64),
    status_filter: CollectionRunStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> CollectionRunsPublic:
    """List collection runs with pagination (Administrator only)."""
    count_stmt = select(func.count()).select_from(CollectionRun)
    list_stmt = select(CollectionRun)

    if source_name:
        count_stmt = count_stmt.where(CollectionRun.source_name == source_name)
        list_stmt = list_stmt.where(CollectionRun.source_name == source_name)
    if status_filter is not None:
        count_stmt = count_stmt.where(CollectionRun.status == status_filter)
        list_stmt = list_stmt.where(CollectionRun.status == status_filter)

    total_count = session.exec(count_stmt).one()
    skip = (page - 1) * page_size
    runs = list(
        session.exec(
            list_stmt.order_by(
                col(CollectionRun.started_at).desc(), col(CollectionRun.id).desc()
            )
            .offset(skip)
            .limit(page_size)
        ).all()
    )
    return CollectionRunsPublic(
        data=[CollectionRunPublic.model_validate(run) for run in runs],
        count=total_count,
        page=page,
        page_size=page_size,
    )


@router.get("/{run_id}", response_model=CollectionRunPublic)
def read_collection_run(
    run_id: uuid.UUID,
    session: SessionDep,
    _current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR)),
    ],
) -> CollectionRunPublic:
    """Retrieve a single collection run by ID (Administrator only)."""
    run = session.get(CollectionRun, run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Exécution de collecte introuvable",
        )
    return CollectionRunPublic.model_validate(run)


@router.get("/{run_id}/tenders", response_model=CollectionRunTendersPublic)
def list_collection_run_tenders(
    run_id: uuid.UUID,
    session: SessionDep,
    _current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> CollectionRunTendersPublic:
    """List tenders created or updated by a collection run (Admin or Commercial Manager)."""
    return TenderService(session).list_tenders_for_run(
        run_id, page=page, page_size=page_size
    )
