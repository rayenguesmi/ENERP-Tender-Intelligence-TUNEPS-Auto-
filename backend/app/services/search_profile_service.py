import uuid

from fastapi import HTTPException, status
from sqlmodel import Session, col, select

from app.models import SearchProfile, get_datetime_utc
from app.schemas.search_profile import SearchProfileCreate, SearchProfileUpdate


class SearchProfileService:
    """Manage configurable TUNEPS search profiles."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def list_profiles(self) -> list[SearchProfile]:
        stmt = select(SearchProfile).order_by(
            col(SearchProfile.is_default).desc(),
            col(SearchProfile.name).asc(),
        )
        return list(self.session.exec(stmt).all())

    def get_profile(self, profile_id: uuid.UUID) -> SearchProfile:
        profile = self.session.get(SearchProfile, profile_id)
        if not profile:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Profil de recherche introuvable",
            )
        return profile

    def get_default_profile(self) -> SearchProfile | None:
        default_profile = self.session.exec(
            select(SearchProfile).where(col(SearchProfile.is_default).is_(True))
        ).first()
        if default_profile:
            return default_profile
        return self.session.exec(
            select(SearchProfile)
            .where(col(SearchProfile.is_active).is_(True))
            .order_by(col(SearchProfile.created_at).asc())
        ).first()

    def _clear_existing_default(self, *, exclude_id: uuid.UUID | None = None) -> None:
        stmt = select(SearchProfile).where(col(SearchProfile.is_default).is_(True))
        if exclude_id is not None:
            stmt = stmt.where(col(SearchProfile.id) != exclude_id)
        for existing in self.session.exec(stmt).all():
            existing.is_default = False
            existing.updated_at = get_datetime_utc()
            self.session.add(existing)
        self.session.flush()

    def create_profile(self, payload: SearchProfileCreate) -> SearchProfile:
        duplicate = self.session.exec(
            select(SearchProfile).where(SearchProfile.name == payload.name)
        ).first()
        if duplicate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Un profil nommé '{payload.name}' existe déjà",
            )

        if payload.is_default:
            self._clear_existing_default()

        now = get_datetime_utc()
        profile = SearchProfile(
            name=payload.name,
            is_active=payload.is_active,
            is_default=payload.is_default,
            keywords_fr=payload.keywords_fr,
            keywords_ar=payload.keywords_ar,
            keywords_en=payload.keywords_en,
            category_codes=payload.category_codes,
            buyers_include=payload.buyers_include,
            buyers_exclude=payload.buyers_exclude,
            locations=payload.locations,
            pub_date_from=payload.pub_date_from,
            pub_date_to=payload.pub_date_to,
            open_only=payload.open_only,
            notes=payload.notes,
            created_at=now,
            updated_at=now,
        )
        self.session.add(profile)
        self.session.commit()
        self.session.refresh(profile)
        return profile

    def update_profile(
        self, profile_id: uuid.UUID, payload: SearchProfileUpdate
    ) -> SearchProfile:
        profile = self.get_profile(profile_id)
        update_data = payload.model_dump(exclude_unset=True)

        if "name" in update_data and update_data["name"] != profile.name:
            duplicate = self.session.exec(
                select(SearchProfile).where(
                    SearchProfile.name == update_data["name"],
                    col(SearchProfile.id) != profile.id,
                )
            ).first()
            if duplicate:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Un profil nommé '{update_data['name']}' existe déjà",
                )

        if update_data.get("is_default") is True:
            self._clear_existing_default(exclude_id=profile.id)

        new_from = update_data.get("pub_date_from", profile.pub_date_from)
        new_to = update_data.get("pub_date_to", profile.pub_date_to)
        if new_from is not None and new_to is not None and new_to < new_from:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="pub_date_to ne peut pas précéder pub_date_from",
            )

        for field_name, value in update_data.items():
            setattr(profile, field_name, value)
        profile.updated_at = get_datetime_utc()
        self.session.add(profile)
        self.session.commit()
        self.session.refresh(profile)
        return profile

    def delete_profile(self, profile_id: uuid.UUID) -> None:
        profile = self.get_profile(profile_id)
        if profile.is_default:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Impossible de supprimer le profil par défaut actif",
            )
        self.session.delete(profile)
        self.session.commit()
