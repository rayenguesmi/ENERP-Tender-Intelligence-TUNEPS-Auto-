from datetime import timedelta
from typing import Any

from sqlmodel import Session, select

from app.models import CollectionRun, CollectionRunStatus, get_datetime_utc

STALE_RUNNING_TIMEOUT = timedelta(minutes=30)


class CollectionRunAlreadyRunningError(RuntimeError):
    """Raised when a collection run is started while another is already running for the same source."""


class CollectionRunService:
    """Service managing CollectionRun lifecycle and concurrency guards."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def expire_stale_runs(self, source_name: str) -> int:
        """Mark any RUNNING run older than 30 minutes as FAILED."""
        now = get_datetime_utc()
        cutoff = now - STALE_RUNNING_TIMEOUT
        statement = select(CollectionRun).where(
            CollectionRun.source_name == source_name,
            CollectionRun.status == CollectionRunStatus.RUNNING,
        )
        stale_count = 0
        for run in self.session.exec(statement).all():
            if run.started_at < cutoff:
                run.status = CollectionRunStatus.FAILED
                run.finished_at = now
                run.error_message = "Exécution expirée après 30 minutes sans finalisation"
                self.session.add(run)
                stale_count += 1
        if stale_count > 0:
            self.session.commit()
        return stale_count

    def get_running_for_source(self, source_name: str) -> CollectionRun | None:
        self.expire_stale_runs(source_name)
        statement = select(CollectionRun).where(
            CollectionRun.source_name == source_name,
            CollectionRun.status == CollectionRunStatus.RUNNING,
        )
        return self.session.exec(statement).first()

    def start_run(
        self,
        *,
        source_name: str = "tuneps",
        details: dict[str, Any] | None = None,
    ) -> CollectionRun:
        """Create a new RUNNING CollectionRun unless one is already active for the source."""
        normalized_source = source_name.strip().lower()
        existing = self.get_running_for_source(normalized_source)
        if existing is not None:
            raise CollectionRunAlreadyRunningError(
                f"A collection run is already running for source '{normalized_source}' (id={existing.id})"
            )

        run = CollectionRun(
            source_name=normalized_source,
            status=CollectionRunStatus.RUNNING,
            details=details or {},
        )
        self.session.add(run)
        self.session.commit()
        self.session.refresh(run)
        return run
