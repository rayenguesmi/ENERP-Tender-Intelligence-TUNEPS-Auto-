import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import EmailStr
from sqlalchemy import DateTime
from sqlalchemy import Enum as SAEnum
from sqlmodel import Field, Relationship, SQLModel

from app.models.common import get_datetime_utc


class RoleName(StrEnum):
    ADMINISTRATOR = "administrator"
    COMMERCIAL_MANAGER = "commercial_manager"
    TECHNICAL_MANAGER = "technical_manager"
    MANAGEMENT = "management"
    READ_ONLY = "read_only"


class RoleBase(SQLModel):
    name: RoleName = Field(
        unique=True,
        index=True,
        sa_type=SAEnum(
            RoleName,
            native_enum=False,
            create_constraint=False,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
            length=50,
        ),
    )
    label_fr: str = Field(max_length=100)
    label_en: str = Field(max_length=100)
    label_ar: str = Field(max_length=100)
    description: str | None = Field(default=None, max_length=255)


class Role(RoleBase, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )
    users: list[User] = Relationship(back_populates="role")


class RolePublic(RoleBase):
    id: uuid.UUID


class UserBase(SQLModel):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    is_active: bool = True
    is_superuser: bool = False
    full_name: str | None = Field(default=None, max_length=255)


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)
    role_id: uuid.UUID | None = None


class UserRegister(SQLModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=255)


class UserUpdate(SQLModel):
    email: EmailStr | None = Field(default=None, max_length=255)
    is_active: bool | None = None
    is_superuser: bool | None = None
    full_name: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    role_id: uuid.UUID | None = None


class UserUpdateMe(SQLModel):
    full_name: str | None = Field(default=None, max_length=255)
    email: EmailStr | None = Field(default=None, max_length=255)


class UpdatePassword(SQLModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class User(UserBase, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    hashed_password: str
    created_at: datetime | None = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )
    role_id: uuid.UUID | None = Field(
        default=None, foreign_key="role.id", nullable=True, index=True
    )
    role: Role | None = Relationship(back_populates="users")


class UserPublic(UserBase):
    id: uuid.UUID
    created_at: datetime | None = None
    role_id: uuid.UUID | None = None
    role: RolePublic | None = None


class UsersPublic(SQLModel):
    data: list[UserPublic]
    count: int
