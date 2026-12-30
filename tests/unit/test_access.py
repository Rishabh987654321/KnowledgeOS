from uuid import uuid4

import pytest
from app.core.access import collection_access
from app.core.roles import Role

ME, SOMEONE = uuid4(), uuid4()


@pytest.mark.parametrize(
    ("role", "visibility", "mine", "granted", "expected"),
    [
        ("owner", "org", False, None, "manage"),
        ("admin", "org", False, None, "manage"),
        ("member", "org", False, None, "write"),
        ("member", "org", True, None, "manage"),
        ("viewer", "org", False, None, "read"),
        ("viewer", "org", True, "manage", "read"),
        # Private: only the grant counts, whatever the role and whoever created it.
        ("owner", "private", False, None, None),
        ("admin", "private", False, None, None),
        ("member", "private", True, None, None),
        ("viewer", "private", False, None, None),
        ("owner", "private", False, "read", "read"),
        ("admin", "private", False, "write", "write"),
        ("member", "private", False, "read", "read"),
        ("member", "private", False, "write", "write"),
        ("member", "private", False, "manage", "manage"),
        ("viewer", "private", False, "read", "read"),
        ("viewer", "private", False, "write", "read"),
        ("viewer", "private", False, "manage", "read"),
    ],
)
def test_access_matrix(
    role: str, visibility: str, mine: bool, granted: str | None, expected: str | None
) -> None:
    access = collection_access(
        role=Role(role),
        user_id=ME,
        visibility=visibility,
        created_by=ME if mine else SOMEONE,
        granted=granted,
    )
    assert access == expected
