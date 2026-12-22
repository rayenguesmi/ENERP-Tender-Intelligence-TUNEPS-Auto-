import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import CurrentUser, SessionDep, require_roles
from app.models import Message, RoleName
from app.schemas import (
    SearchProfileCreate,
    SearchProfilePublic,
    SearchProfileUpdate,
)
from app.services.search_profile_service import SearchProfileService

router = APIRouter(prefix="/search-profiles", tags=["search-profiles"])


@router.get("/", response_model=list[SearchProfilePublic])
def list_search_profiles(
    session: SessionDep,
    _current_user: CurrentUser,
) -> list[SearchProfilePublic]:
    """List configured TUNEPS search profiles."""
    profiles = SearchProfileService(session).list_profiles()
    return [SearchProfilePublic.model_validate(p) for p in profiles]


@router.get("/{profile_id}", response_model=SearchProfilePublic)
def read_search_profile(
    profile_id: uuid.UUID,
    session: SessionDep,
    _current_user: CurrentUser,
) -> SearchProfilePublic:
    """Retrieve a search profile by ID."""
    profile = SearchProfileService(session).get_profile(profile_id)
    return SearchProfilePublic.model_validate(profile)


@router.post(
    "/",
    response_model=SearchProfilePublic,
    status_code=status.HTTP_201_CREATED,
)
def create_search_profile(
    *,
    session: SessionDep,
    _current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
    payload: SearchProfileCreate,
) -> SearchProfilePublic:
    """Create a TUNEPS search profile (Admin or Commercial Manager)."""
    profile = SearchProfileService(session).create_profile(payload)
    return SearchProfilePublic.model_validate(profile)


@router.patch("/{profile_id}", response_model=SearchProfilePublic)
def update_search_profile(
    *,
    profile_id: uuid.UUID,
    session: SessionDep,
    _current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
    payload: SearchProfileUpdate,
) -> SearchProfilePublic:
    """Update a TUNEPS search profile (Admin or Commercial Manager)."""
    profile = SearchProfileService(session).update_profile(profile_id, payload)
    return SearchProfilePublic.model_validate(profile)


@router.delete("/{profile_id}", response_model=Message)
def delete_search_profile(
    profile_id: uuid.UUID,
    session: SessionDep,
    _current_user: Annotated[
        CurrentUser,
        Depends(require_roles(RoleName.ADMINISTRATOR, RoleName.COMMERCIAL_MANAGER)),
    ],
) -> Message:
    """Delete a non-default TUNEPS search profile (Admin or Commercial Manager)."""
    SearchProfileService(session).delete_profile(profile_id)
    return Message(message="Profil de recherche supprimé")
