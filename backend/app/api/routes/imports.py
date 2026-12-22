from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile

from app.api.deps import CurrentUser, SessionDep, require_roles
from app.models import RoleName
from app.schemas import TenderImportResponse
from app.services.import_service import (
    ImportService,
    build_template_csv,
    build_template_xlsx,
)

router = APIRouter(prefix="/imports", tags=["imports"])


@router.get("/template")
def download_import_template(
    _current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
    file_format: Literal["csv", "xlsx"] = Query(default="xlsx", alias="format"),
) -> Response:
    """Download a CSV or XLSX template for manual tender imports."""
    if file_format == "csv":
        return Response(
            content=build_template_csv(),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="enerp-import-modele.csv"',
                "X-Content-Type-Options": "nosniff",
            },
        )
    return Response(
        content=build_template_xlsx(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="enerp-import-modele.xlsx"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/tenders", response_model=TenderImportResponse)
async def import_tenders_file(
    *,
    session: SessionDep,
    current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
    file: UploadFile = File(...),
    dry_run: bool = Form(default=False),
) -> TenderImportResponse:
    """Import tenders from CSV or XLSX (or preview with dry_run=true)."""
    return await ImportService(session).import_tenders(
        upload=file,
        actor=current_user,
        dry_run=dry_run,
    )
