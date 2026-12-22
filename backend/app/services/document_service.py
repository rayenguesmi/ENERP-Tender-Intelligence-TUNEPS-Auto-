import hashlib
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlmodel import Session

from app.core.config import settings
from app.models import AuditLog, TenderDocument, TenderUpdate, User, get_datetime_utc
from app.repositories.tender_repository import TenderRepository
from app.services.storage import (
    DocumentStorageBackend,
    StorageSecurityError,
    build_safe_storage_key,
    get_document_storage,
)

ALLOWED_PDF_MIME_TYPES = frozenset({"application/pdf", "application/x-pdf"})
PDF_MAGIC_HEADER = b"%PDF-"


class DocumentService:
    """Service for secure PDF validation, storage, retrieval, and cleanup."""

    def __init__(
        self,
        session: Session,
        storage: DocumentStorageBackend | None = None,
    ) -> None:
        self.session = session
        self.repo = TenderRepository(session)
        self.storage = storage or get_document_storage()

    def list_documents(self, tender_id: uuid.UUID) -> list[TenderDocument]:
        if not self.repo.get_by_id(tender_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Appel d'offres introuvable",
            )
        return self.repo.list_documents(tender_id)

    async def upload_pdf(
        self,
        *,
        tender_id: uuid.UUID,
        upload: UploadFile,
        document_type: str,
        actor: User,
    ) -> TenderDocument:
        tender = self.repo.get_by_id(tender_id)
        if not tender:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Appel d'offres introuvable",
            )

        original_name = (upload.filename or "").strip()
        if not original_name.lower().endswith(".pdf"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Seuls les fichiers PDF (.pdf) sont autorisés",
            )

        content_type = (upload.content_type or "").lower().split(";")[0].strip()
        if content_type not in ALLOWED_PDF_MIME_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Type MIME invalide : application/pdf requis",
            )

        max_bytes = settings.MAX_DOCUMENT_UPLOAD_BYTES
        content = await upload.read(max_bytes + 1)
        if len(content) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Le fichier PDF est vide",
            )
        if len(content) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"La taille du fichier dépasse la limite autorisée ({max_bytes // (1024 * 1024)} Mo)",
            )
        if not content.startswith(PDF_MAGIC_HEADER):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Signature de fichier PDF invalide",
            )

        display_name, storage_key = build_safe_storage_key(tender_id, original_name)
        try:
            self.storage.save_bytes(storage_key, content)
        except StorageSecurityError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Nom de fichier non sécurisé",
            ) from exc

        checksum = hashlib.sha256(content).hexdigest()
        now = get_datetime_utc()
        doc = TenderDocument(
            tender_id=tender_id,
            uploaded_by_id=actor.id,
            file_name=display_name,
            document_type=document_type.strip() or "other",
            storage_backend=self.storage.backend_name,
            local_path=storage_key,
            mime_type="application/pdf",
            file_size=len(content),
            checksum_sha256=checksum,
            downloaded_at=now,
            created_at=now,
        )
        self.repo.add_document(doc)
        self.repo.add_history(
            [
                TenderUpdate(
                    tender_id=tender_id,
                    changed_by_user_id=actor.id,
                    changed_by_email=actor.email,
                    change_type="document_added",
                    field_name="documents",
                    old_value=None,
                    new_value=display_name,
                    summary=f"Ajout du document PDF : {display_name}",
                    detected_at=now,
                )
            ]
        )
        self.session.add(
            AuditLog(
                actor_user_id=actor.id,
                action="tender.document_uploaded",
                entity_type="tender_document",
                entity_id=str(doc.id),
                details={
                    "tender_id": str(tender_id),
                    "file_name": display_name,
                    "file_size": len(content),
                },
            )
        )
        self.session.commit()
        self.session.refresh(doc)
        return doc

    def get_document_for_download(
        self, tender_id: uuid.UUID, document_id: uuid.UUID
    ) -> tuple[TenderDocument, Path | None, bytes | None]:
        doc = self.repo.get_document(tender_id, document_id)
        if not doc or not doc.local_path:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document introuvable",
            )
        try:
            if not self.storage.exists(doc.local_path):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Fichier physique introuvable dans le stockage",
                )
            local_path = self.storage.resolve_local_path(doc.local_path)
            raw_bytes = None if local_path is not None else self.storage.read_bytes(doc.local_path)
        except StorageSecurityError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Clé de stockage invalide",
            ) from exc
        return doc, local_path, raw_bytes

    def delete_document(
        self, tender_id: uuid.UUID, document_id: uuid.UUID, actor: User
    ) -> None:
        doc = self.repo.get_document(tender_id, document_id)
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document introuvable",
            )
        storage_key = doc.local_path
        file_name = doc.file_name
        now = get_datetime_utc()

        self.repo.delete_document(doc)
        self.repo.add_history(
            [
                TenderUpdate(
                    tender_id=tender_id,
                    changed_by_user_id=actor.id,
                    changed_by_email=actor.email,
                    change_type="document_deleted",
                    field_name="documents",
                    old_value=file_name,
                    new_value=None,
                    summary=f"Suppression du document PDF : {file_name}",
                    detected_at=now,
                )
            ]
        )
        self.session.add(
            AuditLog(
                actor_user_id=actor.id,
                action="tender.document_deleted",
                entity_type="tender_document",
                entity_id=str(document_id),
                details={"tender_id": str(tender_id), "file_name": file_name},
            )
        )
        self.session.commit()

        if storage_key:
            try:
                self.storage.delete(storage_key)
            except StorageSecurityError:
                pass

    def delete_tender_with_documents(
        self, tender_id: uuid.UUID, actor: User
    ) -> None:
        tender = self.repo.get_detail_by_id(tender_id)
        if not tender:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Appel d'offres introuvable",
            )
        storage_keys = [d.local_path for d in tender.documents if d.local_path]
        ref_num = tender.reference_number

        self.repo.delete_tender(tender)
        self.session.add(
            AuditLog(
                actor_user_id=actor.id,
                action="tender.deleted",
                entity_type="tender",
                entity_id=str(tender_id),
                details={"reference_number": ref_num},
            )
        )
        self.session.commit()

        for key in storage_keys:
            try:
                self.storage.delete(key)
            except StorageSecurityError:
                pass
