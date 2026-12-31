import ssl

import pytest
from knowledgeos_db.engine import _encryption


@pytest.mark.parametrize(
    "address",
    ["db.example.test/x", "db.example.test/x?ssl=require", "db.example.test/x?ssl=prefer"],
)
def test_a_database_elsewhere_must_prove_who_it_is(address: str) -> None:
    context = _encryption(f"postgresql+asyncpg://app:secret@{address}")["ssl"]
    assert context.verify_mode is ssl.CERT_REQUIRED
    assert context.check_hostname


@pytest.mark.parametrize("address", ["localhost/x", "127.0.0.1:5432/x", "db/x?ssl=disable"])
def test_a_local_database_needs_no_encryption(address: str) -> None:
    assert _encryption(f"postgresql+asyncpg://app:secret@{address}") == {}
