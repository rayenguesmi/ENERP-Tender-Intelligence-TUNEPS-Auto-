import uuid

from pydantic import BaseModel


class UserRoleAssign(BaseModel):
    role_id: uuid.UUID
