from uuid import UUID

from knowledgeos_db.models import AuditLog
from sqlalchemy.ext.asyncio import AsyncSession


async def record(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    actor_id: UUID,
    action: str,
    target_type: str,
    target_id: UUID,
    details: dict[str, str] | None = None,
) -> None:
    """Written in the same transaction as the change, so neither can exist without the other."""
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details or {},
        )
    )
    await session.flush()
