from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import crud
from app.core.config import settings
from app.models import AuditLog, Role, RoleName, UserCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string


def test_list_roles_seeded_and_protected(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
) -> None:
    forbidden = client.get(
        f"{settings.API_V1_STR}/roles/",
        headers=normal_user_token_headers,
    )
    assert forbidden.status_code == 403

    response = client.get(
        f"{settings.API_V1_STR}/roles/",
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    roles = response.json()
    role_names = {role["name"] for role in roles}
    assert role_names == {
        RoleName.ADMINISTRATOR,
        RoleName.COMMERCIAL_MANAGER,
        RoleName.TECHNICAL_MANAGER,
        RoleName.MANAGEMENT,
        RoleName.READ_ONLY,
    }


def test_effective_role_backward_compatibility(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
) -> None:
    admin_resp = client.get(
        f"{settings.API_V1_STR}/roles/me",
        headers=superuser_token_headers,
    )
    assert admin_resp.status_code == 200
    assert admin_resp.json() == RoleName.ADMINISTRATOR

    normal_resp = client.get(
        f"{settings.API_V1_STR}/roles/me",
        headers=normal_user_token_headers,
    )
    assert normal_resp.status_code == 200
    assert normal_resp.json() == RoleName.READ_ONLY


def test_assign_role_and_audit_log(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    db: Session,
) -> None:
    email = random_email()
    password = random_lower_string()
    user = crud.create_user(
        session=db,
        user_create=UserCreate(email=email, password=password),
    )

    commercial_role = db.exec(
        select(Role).where(Role.name == RoleName.COMMERCIAL_MANAGER)
    ).first()
    assert commercial_role is not None

    forbidden = client.patch(
        f"{settings.API_V1_STR}/roles/users/{user.id}",
        headers=normal_user_token_headers,
        json={"role_id": str(commercial_role.id)},
    )
    assert forbidden.status_code == 403

    response = client.patch(
        f"{settings.API_V1_STR}/roles/users/{user.id}",
        headers=superuser_token_headers,
        json={"role_id": str(commercial_role.id)},
    )
    assert response.status_code == 200
    updated_user = response.json()
    assert updated_user["role_id"] == str(commercial_role.id)
    assert updated_user["role"]["name"] == RoleName.COMMERCIAL_MANAGER

    user_headers = user_authentication_headers(
        client=client, email=email, password=password
    )
    me_role = client.get(f"{settings.API_V1_STR}/roles/me", headers=user_headers)
    assert me_role.status_code == 200
    assert me_role.json() == RoleName.COMMERCIAL_MANAGER

    audit = db.exec(
        select(AuditLog).where(
            AuditLog.action == "user.role_assigned",
            AuditLog.entity_id == str(user.id),
        )
    ).first()
    assert audit is not None
    assert audit.details["new_role_name"] == RoleName.COMMERCIAL_MANAGER


def test_initial_data_assigns_administrator_role_to_superuser_idempotently(
    db: Session,
) -> None:
    from app.initial_data import init as run_initial_data
    from app.models import User

    # Clear role_id on FIRST_SUPERUSER to verify initial_data restores it idempotently
    superuser = db.exec(
        select(User).where(User.email == settings.FIRST_SUPERUSER)
    ).first()
    assert superuser is not None
    superuser.role_id = None
    db.add(superuser)
    db.commit()

    run_initial_data()
    run_initial_data()

    db.expire_all()
    users = db.exec(
        select(User).where(User.email == settings.FIRST_SUPERUSER)
    ).all()
    assert len(users) == 1
    assert users[0].is_superuser is True
    assert users[0].role is not None
    assert users[0].role.name == RoleName.ADMINISTRATOR

    admin_roles = db.exec(
        select(Role).where(Role.name == RoleName.ADMINISTRATOR)
    ).all()
    assert len(admin_roles) == 1
