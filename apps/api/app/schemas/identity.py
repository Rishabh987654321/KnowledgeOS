from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.core.roles import Role

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
# The same rule as the database check: 3 to 40 characters.
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]([a-z0-9-]{1,38}[a-z0-9])$")]
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]


def not_owner(role: Role) -> Role:
    if role is Role.owner:
        raise ValueError("Use ownership transfer to make someone an owner")
    return role


AssignableRole = Annotated[Role, AfterValidator(not_owner)]


class OrganizationOut(BaseModel):
    name: str
    slug: str
    role: Role
    created_at: datetime


class OrganizationCreate(BaseModel):
    name: Name
    slug: Slug


class OrganizationUpdate(BaseModel):
    name: Name


class WorkspaceOut(BaseModel):
    name: str
    slug: str
    role: Role


class MeOut(BaseModel):
    id: UUID
    email: str
    memberships: list[WorkspaceOut]


class DeletionPlan(BaseModel):
    """What deleting the account does to each of the person's organizations."""

    deleted: list[WorkspaceOut] = Field(description="Nobody else is in it, so it goes too.")
    left: list[WorkspaceOut] = Field(description="Stays, with the documents uploaded to it.")
    transfer_first: list[WorkspaceOut] = Field(
        description="It has other people and no other owner. Nothing is deleted until it does."
    )


class AccountDeleted(BaseModel):
    login_deleted: bool = Field(description="False if only the data here could be deleted.")


class SlugAvailability(BaseModel):
    slug: str
    status: Literal["free", "taken", "reserved"]


class MemberOut(BaseModel):
    user_id: UUID
    email: str
    display_name: str | None
    role: Role
    status: Literal["active", "suspended"]
    joined_at: datetime


class MemberUpdate(BaseModel):
    role: AssignableRole


class OwnershipTransfer(BaseModel):
    user_id: UUID


class InvitationCreate(BaseModel):
    email: Email
    role: AssignableRole


class InvitationOut(BaseModel):
    id: UUID
    email: str
    role: Role
    expires_at: datetime
    created_at: datetime


class InvitationCreated(InvitationOut):
    token: str = Field(description="Shown once. Only its hash is stored.")


class InvitationAccept(BaseModel):
    token: str = Field(min_length=20, max_length=200)
