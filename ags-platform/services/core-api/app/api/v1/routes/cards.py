from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from app.api.v1.dependencies import (
    CommonQueryParams,
    CurrentUser,
    get_authenticated_identity,
    get_scoped_db,
)
from app.core.exceptions import NotFoundException
from db_core.models.scan import Card
from db_core.repositories.base import TenantRepository
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/cards", tags=["Cards"])


class CardOut(BaseModel):
    id: uuid.UUID
    player_name: Optional[str]
    card_set: Optional[str]
    year: Optional[int]
    card_number: Optional[str]
    created_at: datetime


@router.get("/", response_model=list[CardOut])
async def list_cards(
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    params: CommonQueryParams = Depends(),
) -> list[CardOut]:
    repo = TenantRepository[Card](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = Card
    cards, total = await repo.list_paginated(
        limit=params.limit, offset=params.offset, sort_by=params.sort_by, order=params.order
    )
    return [
        CardOut(
            id=c.id,
            player_name=c.player_name,
            card_set=c.card_set,
            year=c.year,
            card_number=c.card_number,
            created_at=c.created_at,
        )
        for c in cards
    ]


@router.get("/{card_id}", response_model=CardOut)
async def get_card(
    card_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
) -> CardOut:
    repo = TenantRepository[Card](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = Card
    card = await repo.get_by_id(card_id)
    if not card:
        raise NotFoundException("Card not found")
    return CardOut(
        id=card.id,
        player_name=card.player_name,
        card_set=card.card_set,
        year=card.year,
        card_number=card.card_number,
        created_at=card.created_at,
    )


@router.get("/{card_id}/grading-history")
async def get_card_grading_history(
    card_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
):
    from db_core.repositories.card import CardRepository

    repo = CardRepository(db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id)
    history = await repo.get_grading_history(card_id)
    return history


@router.get("/{card_id}/latest-grade")
async def get_card_latest_grade(
    card_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
):
    from db_core.repositories.card import CardRepository

    repo = CardRepository(db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id)
    latest = await repo.get_latest_grade(card_id)
    if not latest:
        raise NotFoundException("No grading results found for this card")
    return latest
