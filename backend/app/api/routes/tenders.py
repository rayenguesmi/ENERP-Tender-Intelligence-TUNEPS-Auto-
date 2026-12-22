import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, SessionDep, require_roles
from app.models import Message, RoleName, TenderStatus
from app.schemas import (
    SortOrder,
    TenderCategoryPublic,
    TenderCreate,
    TenderDetailPublic,
    TenderDocumentPublic,
    TenderSortField,
    TendersPublic,
    TenderTechnicalUpdate,
    TenderUpdatePublic,
    TenderUpdateRequest,
)
from app.services.classification_service import ClassificationService
from app.services.document_service import DocumentService
from app.services.tender_service import TenderService

router = APIRouter(prefix="/tenders", tags=["tenders"])


@router.get("/categories", response_model=list[TenderCategoryPublic])
def list_tender_categories(
    session: SessionDep, _current_user: CurrentUser
) -> list[TenderCategoryPublic]:
    """List active ENERP tender categories."""
    categories = TenderService(session).list_categories()
    return [TenderCategoryPublic.model_validate(cat) for cat in categories]


@router.get("/", response_model=TendersPublic)
def list_tenders(
    session: SessionDep,
    _current_user: CurrentUser,
    search: str | None = Query(default=None, max_length=200),
    category_id: uuid.UUID | None = Query(default=None),
    status_filter: TenderStatus | None = Query(default=None, alias="status"),
    source_name: str | None = Query(default=None, max_length=64),
    notice_type: str | None = Query(default=None, max_length=32),
    pub_date_from: datetime | None = Query(default=None),
    pub_date_to: datetime | None = Query(default=None),
    deadline_from: datetime | None = Query(default=None),
    deadline_to: datetime | None = Query(default=None),
    is_demo: bool | None = Query(default=None),
    sort_by: TenderSortField = Query(default=TenderSortField.CREATED_AT),
    sort_order: SortOrder = Query(default=SortOrder.DESC),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> TendersPublic:
    """List tenders with search, filtering, sorting, and pagination."""
    return TenderService(session).list_tenders(
        search=search,
        category_id=category_id,
        status_filter=status_filter,
        source_name=source_name,
        notice_type=notice_type,
        pub_date_from=pub_date_from,
        pub_date_to=pub_date_to,
        deadline_from=deadline_from,
        deadline_to=deadline_to,
        is_demo=is_demo,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/",
    response_model=TenderDetailPublic,
    status_code=status.HTTP_201_CREATED,
)
def create_tender(
    *,
    session: SessionDep,
    current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
    payload: TenderCreate,
) -> TenderDetailPublic:
    """Create a new tender (Administrator or Commercial Manager)."""
    return TenderService(session).create_tender(payload, actor=current_user)


@router.post("/reclassify", response_model=dict[str, int])
def reclassify_tenders(
    *,
    session: SessionDep,
    _current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR)),
    ],
    source_name: str | None = Query(default=None, max_length=64),
) -> dict[str, int]:
    """Idempotently reclassify existing tenders using active category rules (Admin only)."""
    return ClassificationService(session).reclassify_all(source_name=source_name)


@router.get("/{tender_id}", response_model=TenderDetailPublic)
def read_tender(
    tender_id: uuid.UUID,
    session: SessionDep,
    _current_user: CurrentUser,
) -> TenderDetailPublic:
    """Retrieve tender details including documents and immutable change history."""
    return TenderService(session).get_tender_detail(tender_id)


@router.patch("/{tender_id}", response_model=TenderDetailPublic)
def update_tender(
    *,
    tender_id: uuid.UUID,
    session: SessionDep,
    current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
    payload: TenderUpdateRequest,
) -> TenderDetailPublic:
    """Update tender fields and record immutable history (Admin or Commercial Manager)."""
    return TenderService(session).update_tender(
        tender_id, payload, actor=current_user
    )


@router.patch("/{tender_id}/technical", response_model=TenderDetailPublic)
def update_tender_technical(
    *,
    tender_id: uuid.UUID,
    session: SessionDep,
    current_user: Annotated[
        CurrentUser,
        Depends(
            require_roles(
                RoleName.ADMINISTRATOR,
                RoleName.COMMERCIAL_MANAGER,
                RoleName.TECHNICAL_MANAGER,
            )
        ),
    ],
    payload: TenderTechnicalUpdate,
) -> TenderDetailPublic:
    """Update technical notes, description, or category (Admin, Commercial, or Technical Manager)."""
    return TenderService(session).update_technical_info(
        tender_id, payload, actor=current_user
    )


@router.delete("/{tender_id}", response_model=Message)
def delete_tender(
    *,
    tender_id: uuid.UUID,
    session: SessionDep,
    current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
) -> Message:
    """Delete a tender and its associated documents (Admin or Commercial Manager)."""
    DocumentService(session).delete_tender_with_documents(
        tender_id, actor=current_user
    )
    return Message(message="Appel d'offres supprimé avec succès")


@router.get("/{tender_id}/history", response_model=list[TenderUpdatePublic])
def list_tender_history(
    tender_id: uuid.UUID,
    session: SessionDep,
    _current_user: CurrentUser,
) -> list[TenderUpdatePublic]:
    """List immutable change history for a tender."""
    return TenderService(session).get_history(tender_id)


@router.get("/{tender_id}/documents", response_model=list[TenderDocumentPublic])
def list_tender_documents(
    tender_id: uuid.UUID,
    session: SessionDep,
    _current_user: CurrentUser,
) -> list[TenderDocumentPublic]:
    """List documents attached to a tender."""
    docs = DocumentService(session).list_documents(tender_id)
    return [TenderDocumentPublic.model_validate(doc) for doc in docs]


@router.post(
    "/{tender_id}/documents",
    response_model=TenderDocumentPublic,
    status_code=status.HTTP_201_CREATED,
)
async def upload_tender_document(
    *,
    tender_id: uuid.UUID,
    session: SessionDep,
    current_user: Annotated[
        CurrentUser,
        Depends(
            require_roles(
                RoleName.ADMINISTRATOR,
                RoleName.COMMERCIAL_MANAGER,
                RoleName.TECHNICAL_MANAGER,
            )
        ),
    ],
    file: Annotated[UploadFile, File(...)],
    document_type: Annotated[str, Form()] = "other",
) -> TenderDocumentPublic:
    """Upload and attach a PDF document to a tender."""
    doc = await DocumentService(session).upload_pdf(
        tender_id=tender_id,
        upload=file,
        document_type=document_type,
        actor=current_user,
    )
    return TenderDocumentPublic.model_validate(doc)


@router.get("/{tender_id}/documents/{document_id}/download")
def download_tender_document(
    tender_id: uuid.UUID,
    document_id: uuid.UUID,
    session: SessionDep,
    _current_user: CurrentUser,
) -> Response:
    """Authorized download of a tender PDF document."""
    doc, local_path, raw_bytes = DocumentService(session).get_document_for_download(
        tender_id, document_id
    )
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f'attachment; filename="{doc.file_name}"',
    }
    if local_path is not None:
        return FileResponse(
            path=local_path,
            media_type=doc.mime_type or "application/pdf",
            filename=doc.file_name,
            headers={"X-Content-Type-Options": "nosniff"},
        )
    return Response(
        content=raw_bytes or b"",
        media_type=doc.mime_type or "application/pdf",
        headers=headers,
    )


@router.delete("/{tender_id}/documents/{document_id}", response_model=Message)
def delete_tender_document(
    *,
    tender_id: uuid.UUID,
    document_id: uuid.UUID,
    session: SessionDep,
    current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
) -> Message:
    """Delete an attached tender document (Admin or Commercial Manager)."""
    DocumentService(session).delete_document(
        tender_id, document_id, actor=current_user
    )
    return Message(message="Document supprimé avec succès")
