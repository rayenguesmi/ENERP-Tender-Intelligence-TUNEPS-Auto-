import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col, select

from app.api.deps import (
    CurrentUser,
    SessionDep,
    get_effective_role,
    require_roles,
)
from app.models import AuditLog, Role, RoleName, RolePublic, User, UserPublic
from app.schemas import UserRoleAssign

router = APIRouter(prefix="/roles", tags=["roles"])


@router.get(
    "/",
    dependencies=[Depends(require_roles(RoleName.ADMINISTRATOR))],
    response_model=list[RolePublic],
)
def list_roles(session: SessionDep) -> Any:
    """List all ENERP RBAC roles (administrator only)."""
    roles = session.exec(select(Role).order_by(col(Role.name))).all()
    return [RolePublic.model_validate(role) for role in roles]


@router.get("/me", response_model=RoleName)
def read_my_effective_role(current_user: CurrentUser) -> RoleName:
    """Return the authenticated user's effective RBAC role."""
    return get_effective_role(current_user)


@router.patch(
    "/users/{user_id}",
    dependencies=[Depends(require_roles(RoleName.ADMINISTRATOR))],
    response_model=UserPublic,
)
def assign_user_role(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    user_id: uuid.UUID,
    payload: UserRoleAssign,
) -> Any:
    """Assign an RBAC role to a user (administrator only) and record an audit log."""
    user = session.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    role = session.get(Role, payload.role_id)
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")

    previous_role_id = str(user.role_id) if user.role_id else None
    user.role_id = role.id
    session.add(user)
    session.add(
        AuditLog(
            actor_user_id=current_user.id,
            action="user.role_assigned",
            entity_type="user",
            entity_id=str(user.id),
            details={
                "previous_role_id": previous_role_id,
                "new_role_id": str(role.id),
                "new_role_name": role.name,
            },
        )
    )
    session.commit()
    session.refresh(user)
    return user
