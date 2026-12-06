from collections.abc import Sequence
from itertools import batched

from sqlalchemy import select
from sqlalchemy.orm import Session

from decorators.database import INJECTED_SESSION, begin_session
from models.storefront_app import StorefrontApp, StorefrontAppStatus

from .base_handler import DBBaseHandler

# Keeps each IN list well under every database's bound-parameter limit.
APP_ID_CHUNK_SIZE = 1000


class DBStorefrontAppsHandler(DBBaseHandler):
    @begin_session
    def get_apps(
        self,
        storefront: str,
        app_ids: Sequence[int],
        session: Session = INJECTED_SESSION,
    ) -> dict[int, StorefrontApp]:
        apps: dict[int, StorefrontApp] = {}
        for chunk in batched(app_ids, APP_ID_CHUNK_SIZE, strict=False):
            for app in session.scalars(
                select(StorefrontApp).where(
                    StorefrontApp.storefront == storefront,
                    StorefrontApp.app_id.in_(chunk),
                )
            ).all():
                apps[app.app_id] = app
        return apps

    @begin_session
    def save_apps(
        self, apps: Sequence[StorefrontApp], session: Session = INJECTED_SESSION
    ) -> None:
        """Insert new apps and store the changes made to loaded ones."""
        for app in apps:
            session.merge(app)

    @begin_session
    def get_dlcs(
        self,
        storefront: str,
        parent_app_id: int,
        session: Session = INJECTED_SESSION,
    ) -> Sequence[StorefrontApp]:
        return session.scalars(
            select(StorefrontApp)
            .where(
                StorefrontApp.storefront == storefront,
                StorefrontApp.parent_app_id == parent_app_id,
                StorefrontApp.status == StorefrontAppStatus.DLC,
            )
            .order_by(StorefrontApp.name)
        ).all()

    @begin_session
    def get_apps_by_status(
        self,
        storefront: str,
        status: StorefrontAppStatus,
        session: Session = INJECTED_SESSION,
    ) -> Sequence[StorefrontApp]:
        return session.scalars(
            select(StorefrontApp)
            .where(
                StorefrontApp.storefront == storefront,
                StorefrontApp.status == status,
            )
            .order_by(StorefrontApp.name)
        ).all()
