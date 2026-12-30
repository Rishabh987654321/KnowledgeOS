"""Collection access, as defined in docs/Security.md. The only place that decides it."""

from enum import StrEnum
from uuid import UUID

from app.core.roles import Role


class Access(StrEnum):
    read = "read"
    write = "write"
    manage = "manage"

    def at_least(self, minimum: Access) -> bool:
        order = list(Access)
        return order.index(self) >= order.index(minimum)


def collection_access(
    *,
    role: Role,
    user_id: UUID,
    visibility: str,
    created_by: UUID,
    granted: str | None,
) -> Access | None:
    """`granted` is the person's own row in collection_members. None means no access at all."""
    if visibility == "private":
        # Owners and admins get nothing extra here. They have to grant themselves access.
        level = Access(granted) if granted else None
    elif role.at_least(Role.admin) or user_id == created_by:
        level = Access.manage
    else:
        level = Access.write
    if level and role is Role.viewer:
        return Access.read  # a viewer can never write, whatever they were given
    return level
