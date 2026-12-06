from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import TIMESTAMP, Boolean, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import BaseModel
from utils.database import CustomJSON


class StorefrontAppStatus(enum.StrEnum):
    # Shown in the library as a card of its own.
    GAME = "game"
    # Shown only on its parent game's page.
    DLC = "dlc"
    # Never shown, so a sync doesn't bring it back.
    IGNORED = "ignored"


class StorefrontAppVR(enum.StrEnum):
    NONE = "none"
    OPTIONAL = "optional"
    ONLY = "only"


class StorefrontApp(BaseModel):
    """How an app a store sells is classified: a game, a DLC or something to ignore."""

    __tablename__ = "storefront_apps"
    __table_args__ = (
        UniqueConstraint("storefront", "app_id", name="unique_storefront_app"),
        Index("ix_storefront_apps_parent", "storefront", "parent_app_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    storefront: Mapped[str] = mapped_column(String(length=32))
    app_id: Mapped[int] = mapped_column(Integer())
    name: Mapped[str] = mapped_column(String(length=400), default="")

    # What the store said, kept so a rule change needs no new lookup.
    store_found: Mapped[bool | None] = mapped_column(Boolean(), default=None)
    store_type: Mapped[str | None] = mapped_column(String(length=50), default=None)
    store_category_ids: Mapped[list[int]] = mapped_column(CustomJSON(), default=list)
    store_genres: Mapped[list[str]] = mapped_column(CustomJSON(), default=list)
    store_parent_app_id: Mapped[int | None] = mapped_column(Integer(), default=None)
    checked_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), default=None
    )

    status: Mapped[str] = mapped_column(
        String(length=16), default=StorefrontAppStatus.GAME
    )
    reason: Mapped[str | None] = mapped_column(String(length=100), default=None)
    vr: Mapped[str] = mapped_column(String(length=16), default=StorefrontAppVR.NONE)
    parent_app_id: Mapped[int | None] = mapped_column(Integer(), default=None)
