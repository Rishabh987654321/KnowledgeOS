from enum import StrEnum


class Role(StrEnum):
    viewer = "viewer"
    member = "member"
    admin = "admin"
    owner = "owner"

    def at_least(self, minimum: Role) -> bool:
        order = list(Role)
        return order.index(self) >= order.index(minimum)
