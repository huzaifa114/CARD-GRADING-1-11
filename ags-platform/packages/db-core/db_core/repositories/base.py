from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Generic, Optional, Protocol, TypeVar, runtime_checkable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


@runtime_checkable
class HasOrgId(Protocol):
    id: Any
    org_id: Any
    created_at: Any


@runtime_checkable
class HasSoftDelete(HasOrgId, Protocol):
    deleted_at: Any


T = TypeVar("T", bound="HasOrgId")


class TenantRepository(Generic[T]):
    """
    Generic base repository that enforces hierarchical scoping on ALL queries.
    Enforces org_id, and optionally dealer_id/client_id if provided.
    Never bypasses RLS — org_id is always applied at the application layer.
    """

    model: type[T]

    def __init__(
        self,
        session: AsyncSession,
        org_id: uuid.UUID,
        dealer_id: Optional[uuid.UUID] = None,
        client_id: Optional[uuid.UUID] = None,
    ) -> None:
        self.db = session
        self.org_id = org_id
        self.dealer_id = dealer_id
        self.client_id = client_id

    def _apply_scopes(self, stmt: Any) -> Any:
        """Apply org, dealer, and client filters to a statement."""
        stmt = stmt.where(self.model.org_id == self.org_id)  # type: ignore[attr-defined]

        if self.dealer_id and hasattr(self.model, "dealer_id"):
            stmt = stmt.where(self.model.dealer_id == self.dealer_id)  # type: ignore[attr-defined]

        if self.client_id and hasattr(self.model, "client_id"):
            stmt = stmt.where(self.model.client_id == self.client_id)  # type: ignore[attr-defined]

        if hasattr(self.model, "deleted_at"):
            stmt = stmt.where(
                self.model.deleted_at.is_(None)  # type: ignore[attr-defined]
            )
        return stmt

    async def get_by_id(self, entity_id: uuid.UUID) -> Optional[T]:
        stmt = select(self.model).where(self.model.id == entity_id)  # type: ignore[attr-defined]
        stmt = self._apply_scopes(stmt)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_or_raise(self, entity_id: uuid.UUID) -> T:
        from shared_schemas.exceptions import NotFoundException

        entity = await self.get_by_id(entity_id)
        if entity is None:
            raise NotFoundException(f"{self.model.__name__} {entity_id} not found")
        return entity

    def validate_ownership(self, entity: Any) -> None:
        """
        Explicitly validate that an entity belongs to the current tenant scope.
        Useful for entities fetched via join or other means that might bypass standard scoping.
        """
        from app.core.exceptions import ForbiddenException

        if entity.org_id != self.org_id:
            raise ForbiddenException("Access denied: Organization mismatch")

        if self.dealer_id and hasattr(entity, "dealer_id") and entity.dealer_id != self.dealer_id:
            raise ForbiddenException("Access denied: Dealer mismatch")

        if self.client_id and hasattr(entity, "client_id") and entity.client_id != self.client_id:
            raise ForbiddenException("Access denied: Client mismatch")

    async def list_paginated(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        sort_by: Optional[str] = "created_at",
        order: str = "desc",
    ) -> tuple[list[T], int]:
        """Scoped and paginated list with dynamic sorting."""
        base_stmt = self._apply_scopes(select(self.model))

        # Count total
        count_result = await self.db.execute(select(func.count()).select_from(base_stmt.subquery()))
        total: int = count_result.scalar_one()

        # Sorting
        stmt = base_stmt
        if sort_by and hasattr(self.model, sort_by):
            sort_attr = getattr(self.model, sort_by)
            if order.lower() == "desc":
                stmt = stmt.order_by(sort_attr.desc())
            else:
                stmt = stmt.order_by(sort_attr.asc())
        elif hasattr(self.model, "created_at"):
            stmt = stmt.order_by(self.model.created_at.desc())  # type: ignore[attr-defined]

        # Pagination
        data_result = await self.db.execute(stmt.limit(limit).offset(offset))
        return list(data_result.scalars().all()), total

    async def save(self, entity: T) -> T:
        self.db.add(entity)
        await self.db.flush()
        await self.db.refresh(entity)
        return entity

    async def soft_delete(self, entity_id: uuid.UUID) -> bool:
        entity = await self.get_by_id(entity_id)
        if entity is None:
            return False
        if not hasattr(entity, "deleted_at"):
            raise TypeError(f"{self.model.__name__} does not support soft delete")
        # FIX #5: use timezone-aware UTC timestamp
        entity.deleted_at = datetime.now(timezone.utc)  # type: ignore[attr-defined]
        await self.db.flush()
        return True

    async def audit_log(
        self,
        action: str,
        actor_id: Optional[uuid.UUID] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[uuid.UUID] = None,
        before_json: Optional[dict[str, Any]] = None,
        after_json: Optional[dict[str, Any]] = None,
        metadata_json: Optional[dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        """Centralized audit logger that respects hierarchical multi-tenancy."""
        from db_core.models.mlops import AuditLog

        log = AuditLog(
            id=uuid.uuid4(),
            org_id=self.org_id,
            dealer_id=self.dealer_id,
            client_id=self.client_id,
            actor_id=actor_id,
            action=action,
            entity_type=entity_type or self.model.__name__,
            entity_id=entity_id,
            before_json=before_json,
            after_json=after_json,
            metadata_json=metadata_json,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.db.add(log)
        await self.db.flush()
