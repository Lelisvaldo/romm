from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    TIMESTAMP,
    BigInteger,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import BaseModel


class StorefrontAccount(BaseModel):
    """A user's account on a store signed in through OAuth, with its sealed tokens."""

    __tablename__ = "storefront_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "storefront", name="unique_storefront_account"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    storefront: Mapped[str] = mapped_column(String(length=32))
    account_id: Mapped[str] = mapped_column(String(length=64))
    username: Mapped[str] = mapped_column(String(length=255), default="")
    # The tokens, sealed with utils.secret_box so the database never holds them.
    sealed_tokens: Mapped[str] = mapped_column(Text())
    last_synced_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), default=None
    )


class StorefrontLibraryEntry(BaseModel):
    """A game a user owns on a store other than Steam, linked to its rom."""

    __tablename__ = "storefront_library_entries"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "storefront", "app_id", name="unique_storefront_library_entry"
        ),
        Index("ix_storefront_library_entries_rom_id", "rom_id"),
        Index("ix_storefront_library_entries_app", "storefront", "app_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    rom_id: Mapped[int] = mapped_column(ForeignKey("roms.id", ondelete="CASCADE"))
    storefront: Mapped[str] = mapped_column(String(length=32))
    app_id: Mapped[int] = mapped_column(BigInteger())
    # The store page's path segment, as the store names it.
    slug: Mapped[str | None] = mapped_column(String(length=255), default=None)
    # The store's own text id for launching, where app_id only stands in for it.
    launch_ref: Mapped[str | None] = mapped_column(String(length=255), default=None)
    playtime_minutes: Mapped[int] = mapped_column(Integer(), default=0)
    last_played_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), default=None
    )
