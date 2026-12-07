import asyncio
import html
import json
import secrets
from typing import Annotated, Any, Final, cast
from urllib.parse import quote

from fastapi import Body, Form, HTTPException
from fastapi import Path as PathVar
from fastapi import Query, Request, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from adapters.services.epic import EPIC_LOGIN_URL
from adapters.services.gog import gog_login_url
from adapters.services.steam import SteamOpenIDService
from adapters.services.xbox import xbox_login_url
from config import STEAM_API_KEY
from decorators.auth import protected_route
from endpoints.forms.identity import UserForm
from endpoints.permissions import emit_permissions_changed
from endpoints.responses import TaskExecutionResponse
from endpoints.responses.identity import (
    InviteLinkSchema,
    SteamLoginSchema,
    StorefrontAccountSchema,
    StorefrontLoginSchema,
    StorefrontShowcaseSchema,
    UserSchema,
)
from endpoints.tasks import assert_task_worker, build_task_execution_response
from exceptions.database_exceptions import LastAdminError
from handler.audit_handler import (
    AuditActor,
    AuditTarget,
    change,
    changed_fields,
    client_ip,
    record,
)
from handler.auth.base_handler import auth_handler
from handler.auth.constants import Scope
from handler.auth.dependencies import assert_admin_for_admin
from handler.battlenet_library_handler import (
    BATTLENET,
    BattlenetLibraryError,
    link_battlenet_account,
    unlink_battlenet_account,
)
from handler.database import (
    db_client_token_handler,
    db_device_handler,
    db_steam_library_handler,
    db_storefront_library_handler,
    db_user_handler,
)
from handler.device_install import device_install_handler
from handler.ea_library_handler import (
    EA,
    EaLibraryError,
    link_ea_account,
    unlink_ea_account,
)
from handler.epic_library_handler import (
    EPIC,
    EpicLibraryError,
    link_epic_account,
    unlink_epic_account,
)
from handler.filesystem import fs_asset_handler
from handler.filesystem.assets_handler import (
    build_asset_file_response,
    validate_image_upload,
)
from handler.gog_library_handler import (
    GOG,
    GogLibraryError,
    link_gog_account,
    unlink_gog_account,
)
from handler.metadata import meta_ra_handler
from handler.metadata.ra_handler import RAUserProgression
from handler.notification_handler import notify
from handler.redis_handler import QUEUES_BY_NAME, has_live_worker
from handler.socket_handler import close_client_token_sockets
from handler.steam_library_handler import (
    STEAM,
    SteamLibraryError,
    link_steam_profile,
    resolve_steam_account,
    unlink_steam_profile,
)
from handler.storefront_rules import load_storefront_rules
from handler.ubisoft_library_handler import (
    UBISOFT,
    UbisoftLibraryError,
    link_ubisoft_account,
    unlink_ubisoft_account,
)
from handler.xbox_library_handler import (
    XBOX,
    XboxLibraryError,
    link_xbox_account,
    unlink_xbox_account,
)
from logger.logger import log
from models.audit_event import AuditAction
from models.notification import NotificationKind, NotificationLevel
from models.user import TEXT_FIELD_LENGTH, Role, User
from tasks.registry import (
    SYNC_BATTLENET_LIBRARIES_SPEC,
    SYNC_BATTLENET_LIBRARIES_TASK,
    SYNC_EA_LIBRARIES_SPEC,
    SYNC_EA_LIBRARIES_TASK,
    SYNC_EPIC_LIBRARIES_SPEC,
    SYNC_EPIC_LIBRARIES_TASK,
    SYNC_GOG_LIBRARIES_SPEC,
    SYNC_GOG_LIBRARIES_TASK,
    SYNC_STEAM_LIBRARIES_SPEC,
    SYNC_STEAM_LIBRARIES_TASK,
    SYNC_UBISOFT_LIBRARIES_SPEC,
    SYNC_UBISOFT_LIBRARIES_TASK,
    SYNC_XBOX_LIBRARIES_SPEC,
    SYNC_XBOX_LIBRARIES_TASK,
    enqueue_task,
)
from tasks.tasks import TaskSpec
from utils.router import APIRouter
from utils.urls import get_public_base_url
from utils.validation import (
    ValidationError,
    validate_email,
    validate_password,
    validate_username,
)

router = APIRouter(
    prefix="/users",
    tags=["users"],
)


# What a user edit reports; ui_settings and avatars change too often to be news.
_USER_EDIT_AUDIT_FIELDS: Final = (
    "username",
    "email",
    "hashed_password",
    "role",
    "enabled",
)


def _record_user_edit(
    request: Request, before: User, after: User, cleaned_data: dict[str, Any]
) -> None:
    changed = changed_fields(
        before, after, [f for f in _USER_EDIT_AUDIT_FIELDS if f in cleaned_data]
    )
    if not changed:
        return
    data: dict[str, Any] = {
        "changed": ["password" if f == "hashed_password" else f for f in changed]
    }
    for field in ("username", "role", "enabled"):
        if field in changed:
            data[field] = change(before, after, field)
    record(AuditAction.USER_EDIT, request, AuditTarget.of_user(after), data)


async def _submitted_value(
    request: Request, name: str, parsed: str | None
) -> str | None:
    """Return a form-model field, keeping a submitted "" the model reads as absent."""
    if parsed is None and (await request.form()).get(name) == "":
        return ""
    return parsed


async def _verify_account_holder(
    request: Request, db_user: User, current_password: str | None
) -> None:
    """Require password or session proof for sensitive self-edits."""
    if db_user.has_password:
        if not current_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Your current password is required to change your username, password or email",
            )
        # bcrypt takes ~250ms, which would stall the event loop.
        if not await asyncio.to_thread(
            auth_handler.verify_password, current_password, db_user.hashed_password
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Current password is incorrect",
            )
        return

    # With no password to check, only a sign-in session (OIDC, for these
    # accounts) proves the holder; long-lived tokens are refused.
    if not auth_handler.is_session_authenticated(request, db_user.username):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sign in to the web interface to change the username, password or email of this account",
        )


def _assert_can_manage_user(request: Request, target: User) -> None:
    """Allow acting on yourself, or on another user with USERS_WRITE in the credential."""
    if target.id == request.user.id:
        return
    if Scope.USERS_WRITE not in request.auth.scopes:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    assert_admin_for_admin(
        request, target.role, "Only an administrator can manage admin users"
    )


@protected_route(
    router.post,
    "",
    [],
    status_code=status.HTTP_201_CREATED,
)
def add_user(
    request: Request,
    username: str = Body(..., embed=True),
    email: str = Body(..., embed=True),
    password: str = Body(..., embed=True),
    role: str = Body(..., embed=True),
) -> UserSchema:
    """Create user endpoint

    Args:
        request (Request): Fastapi Requests object
        username (str): User username
        password (str): User password
        email (str): User email
        role (str): RomM Role object represented as string

    Returns:
        UserSchema: Newly created user
    """

    admins_exist = len(db_user_handler.get_admin_users()) > 0

    # If there are admin users already, enforce the USERS_WRITE scope.
    if Scope.USERS_WRITE not in request.auth.scopes and admins_exist:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden",
        )

    coerced_role = Role.coerce(role)
    if admins_exist:
        assert_admin_for_admin(
            request, coerced_role, "Only an administrator can create admin users"
        )

    try:
        validate_username(username)
        validate_password(password)
        validate_email(email)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.message,
        ) from exc

    if db_user_handler.get_user_by_username(username):
        msg = f"Username {username} already exists"
        log.error(msg)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=msg,
        )

    if email and db_user_handler.get_user_by_email(email):
        msg = f"User with email {email} already exists"
        log.error(msg)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=msg,
        )

    user = User(
        username=username.lower(),
        hashed_password=auth_handler.get_password_hash(password),
        email=email.lower() or None,
        role=coerced_role,
    )

    created_user = db_user_handler.add_user(user)
    record(
        AuditAction.USER_CREATE,
        request,
        AuditTarget.of_user(created_user),
        {"role": created_user.role},
    )

    return UserSchema.model_validate(created_user)


@protected_route(
    router.post,
    "/invite-link",
    [],
    status_code=status.HTTP_201_CREATED,
)
def create_invite_link(
    request: Request, role: str, expiration: int | None = None
) -> InviteLinkSchema:
    """Create an invite link for a user.

    Args:
        request (Request): FastAPI Request object
        role (str): The role of the user
        expiration (int | None): Token expiration in seconds. Defaults to
            the INVITE_TOKEN_EXPIRY_SECONDS environment variable.

    Returns:
        InviteLinkSchema: Invite link
    """

    admins_exist = len(db_user_handler.get_admin_users()) > 0

    if Scope.USERS_WRITE not in request.auth.scopes and admins_exist:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden",
        )

    if role not in [r.value for r in Role]:
        msg = f"Role {role} is not valid"
        log.error(msg)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=msg,
        )

    if admins_exist:
        assert_admin_for_admin(
            request,
            Role.coerce(role),
            "Only an administrator can create admin invite links",
        )

    if expiration is not None and expiration <= 0:
        msg = "Invite link expiration must be a positive integer"
        log.error(msg)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=msg,
        )

    token = auth_handler.generate_invite_link_token(
        request.user, role=role, expiration=expiration
    )
    return InviteLinkSchema.from_token(token)


@router.post("/register", status_code=status.HTTP_201_CREATED)
def create_user_from_invite(
    request: Request,
    username: str = Body(..., embed=True),
    email: str = Body(..., embed=True),
    password: str = Body(..., embed=True),
    token: str = Body(..., embed=True),
) -> UserSchema:
    """Create user endpoint with invite link

    Args:
        username (str): User username
        email (str): User email
        password (str): User password
        token (str): Invite link token

    Returns:
        UserSchema: Newly created user
    """

    # Ahead of the "already exists" checks, which would otherwise enumerate
    # accounts for an invalid token. Not consumed, so a retry keeps the invite.
    auth_handler.assert_invite_link_token_valid(token)

    try:
        validate_username(username)
        validate_password(password)
        validate_email(email)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.message,
        ) from exc

    if db_user_handler.get_user_by_username(username):
        msg = f"Username {username} already exists"
        log.error(msg)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=msg,
        )

    if email and db_user_handler.get_user_by_email(email):
        msg = f"User with email {email} already exists"
        log.error(msg)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=msg,
        )

    role = auth_handler.consume_invite_link_token(token)
    user = User(
        username=username.lower(),
        hashed_password=auth_handler.get_password_hash(password),
        email=email.lower() or None,
        role=Role.coerce(role),
    )

    created_user = db_user_handler.add_user(user)
    record(
        AuditAction.USER_REGISTER,
        AuditActor.for_user(created_user, ip_address=client_ip(request)),
        AuditTarget.of_user(created_user),
        {"role": created_user.role, "via": "invite"},
    )

    return UserSchema.model_validate(created_user)


@protected_route(router.get, "", [Scope.USERS_READ])
def get_users(request: Request) -> list[UserSchema]:
    """Get all users endpoint

    Args:
        request (Request): Fastapi Request object

    Returns:
        list[UserSchema]: All users stored in the RomM's database
    """

    return [UserSchema.model_validate(u) for u in db_user_handler.get_users()]


@protected_route(router.get, "/identifiers", [Scope.USERS_READ])
def get_user_identifiers(
    request: Request,
) -> list[int]:
    """Get all user identifiers endpoint

    Args:
        request (Request): Fastapi Request object

    Returns:
        list[int]: All user ids stored in the RomM's database
    """

    users = db_user_handler.get_users(only_fields=[User.id])
    return [u.id for u in users]


@protected_route(router.get, "/me", [Scope.ME_READ])
def get_current_user(request: Request) -> UserSchema | None:
    """Get current user endpoint

    Args:
        request (Request): Fastapi Request object

    Returns:
        UserSchema | None: Current user
    """

    return UserSchema.from_orm_with_request(request.user, request)


@protected_route(router.get, "/{id}", [Scope.USERS_READ])
def get_user(request: Request, id: int) -> UserSchema:
    """Get user endpoint

    Args:
        request (Request): Fastapi Request object

    Returns:
        UserSchem: User stored in the RomM's database
    """

    user = db_user_handler.get_user(id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    return UserSchema.model_validate(user)


@protected_route(
    router.get,
    "/{id}/avatar",
    [Scope.ASSETS_READ],
    responses={status.HTTP_404_NOT_FOUND: {}},
)
def get_user_avatar(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> FileResponse:
    """Serve a user's avatar image. Avatars are public to any authenticated
    user (rendered next to community content, activity, and user lists)."""
    user = db_user_handler.get_user(id)
    if not user or not user.avatar_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Avatar not found"
        )

    try:
        file_path = fs_asset_handler.validate_path(user.avatar_path)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Avatar not found"
        ) from None

    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Avatar not found"
        )

    return build_asset_file_response(file_path)


@protected_route(router.put, "/{id}", [Scope.ME_WRITE])
async def update_user(
    request: Request, id: int, form_data: Annotated[UserForm, Form()]
) -> UserSchema:
    """Update user endpoint

    Args:
        request (Request): Fastapi Requests object
        user_id (int): User internal id
        form_data (Annotated[UserUpdateForm, Depends): Form Data with user updated info

    Raises:
        HTTPException: User is not found in database
        HTTPException: Username already in use by another user

    Returns:
        UserSchema: Updated user info
    """

    db_user = db_user_handler.get_user(id)
    if not db_user:
        msg = f"Username with id {id} not found"
        log.error(msg)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)

    _assert_can_manage_user(request, db_user)

    email = await _submitted_value(request, "email", form_data.email)
    ra_username = await _submitted_value(request, "ra_username", form_data.ra_username)

    # Usernames and emails match case-insensitively, so a case-only edit is no change.
    new_username = (
        form_data.username
        if form_data.username and form_data.username.lower() != db_user.username.lower()
        else None
    )
    new_email = (
        email
        if email is not None and email.lower() != (db_user.email or "").lower()
        else None
    )

    if (
        db_user.id == request.user.id
        and new_email is not None
        and db_user.email_managed_by_oidc
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your email is managed by your identity provider",
        )

    # Login is by username, so renaming locks the owner out as surely as a new password.
    if db_user.id == request.user.id and (
        new_username or form_data.password or new_email is not None
    ):
        await _verify_account_holder(request, db_user, form_data.current_password)

    cleaned_data: dict[str, Any] = {}

    if new_username:
        try:
            validate_username(new_username)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=exc.message,
            ) from exc

        if db_user_handler.get_user_by_username(new_username):
            msg = f"Username {new_username} already exists"
            log.error(msg)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=msg,
            )

        cleaned_data["username"] = new_username.lower()

    if form_data.password:
        try:
            validate_password(form_data.password)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=exc.message,
            ) from exc
        cleaned_data["hashed_password"] = await asyncio.to_thread(
            auth_handler.get_password_hash, form_data.password
        )

    if new_email is not None:
        try:
            validate_email(new_email)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=exc.message,
            ) from exc

        if new_email and db_user_handler.get_user_by_email(new_email):
            msg = f"User with email {new_email} already exists"
            log.error(msg)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=msg,
            )

        cleaned_data["email"] = new_email.lower() or None

    # You can't change your own role
    if form_data.role and request.user.id != id:
        cleaned_data["role"] = Role.coerce(form_data.role)
        assert_admin_for_admin(
            request,
            cleaned_data["role"],
            "Only an administrator can grant the admin role",
        )

    # You can't disable yourself
    if form_data.enabled is not None and request.user.id != id:
        cleaned_data["enabled"] = form_data.enabled

    if ra_username:
        cleaned_data["ra_username"] = ra_username
    elif ra_username == "" and db_user.ra_username:
        # The synced progression belongs to the unlinked profile.
        cleaned_data["ra_username"] = None
        cleaned_data["ra_progression"] = {}

    if form_data.ui_settings is not None:
        try:
            ui_settings = json.loads(form_data.ui_settings)
            if not isinstance(ui_settings, dict):
                msg = f"Invalid ui_settings JSON: {ui_settings}"
                log.error(msg)
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=msg,
                )
            cleaned_data["ui_settings"] = ui_settings
        except (json.JSONDecodeError, ValueError) as exc:
            msg = f"Invalid ui_settings JSON: {str(exc)}"
            log.error(msg)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=msg,
            ) from exc

    if form_data.avatar is not None and form_data.avatar.filename is not None:
        safe_extension = validate_image_upload(form_data.avatar, label="Avatar")

        user_avatar_path = fs_asset_handler.build_avatar_path(user=db_user)
        file_name = f"avatar.{safe_extension}"

        await fs_asset_handler.write_file(
            file=form_data.avatar.file, path=user_avatar_path, filename=file_name
        )
        file_location = f"{user_avatar_path}/{file_name}"
        cleaned_data["avatar_path"] = file_location

    if cleaned_data:
        # Sessions are keyed by username, so the old one is what identifies
        # them once the update has renamed the account.
        previous_username = db_user.username
        creds_updated = cleaned_data.get("username") or cleaned_data.get(
            "hashed_password"
        )

        try:
            await auth_handler.apply_user_update(
                id,
                cleaned_data,
                revoke_sessions_for=previous_username if creds_updated else None,
                keep_an_admin=True,
            )
        except LastAdminError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot demote the last admin user",
            ) from exc

        if creds_updated and request.user.id == id:
            request.session.clear()

        # A role change alters the user's effective permissions; tell their UI.
        if "role" in cleaned_data:
            await emit_permissions_changed(id)
            if cleaned_data["role"] != db_user.role:
                await notify(
                    id,
                    NotificationKind.ROLE_CHANGED,
                    NotificationLevel.INFO,
                    {"role": cleaned_data["role"]},
                    actor_id=request.user.id,
                )

        if cleaned_data.get("enabled") is False:
            await close_client_token_sockets(
                db_client_token_handler.get_token_ids_by_users([id])
            )

    before = db_user
    db_user = db_user_handler.get_user(id)
    if not db_user:
        msg = f"Username with id {id} not found"
        log.error(msg)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
    _record_user_edit(request, before, db_user, cleaned_data)

    return UserSchema.model_validate(db_user)


@protected_route(
    router.delete,
    "/{id}",
    [Scope.USERS_WRITE],
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_404_NOT_FOUND: {},
    },
)
async def delete_user(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> None:
    """Delete a user by ID.

    Raises:
        HTTPException: User is not found in database
        HTTPException: User deleting itself
        HTTPException: User is the last admin user
    """

    user = db_user_handler.get_user(id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # You can't delete the user you're logged in as
    if request.user.id == id:
        raise HTTPException(status_code=400, detail="You cannot delete yourself")

    _assert_can_manage_user(request, user)

    token_ids = db_client_token_handler.get_token_ids_by_users([id])
    device_ids = [device.id for device in db_device_handler.get_devices(user_id=id)]
    try:
        db_user_handler.delete_user(id, keep_an_admin=True)
    except LastAdminError as exc:
        raise HTTPException(
            status_code=400, detail="You cannot delete the last admin user"
        ) from exc
    await close_client_token_sockets(token_ids)
    for device_id in device_ids:
        await device_install_handler.discard_for_device(device_id)
    record(
        AuditAction.USER_DELETE,
        request,
        AuditTarget.of_user(user),
        {"role": user.role},
    )

    # Remove the user's folder
    user_avatar_path = fs_asset_handler.build_avatar_path(user=user)
    try:
        await fs_asset_handler.remove_directory(user_avatar_path)
    except FileNotFoundError:
        log.warning(f"Couldn't find avatar directory to delete for {user.username}")


@protected_route(
    router.post,
    "/{id}/ra/refresh",
    [Scope.ME_WRITE],
    status_code=status.HTTP_200_OK,
    summary="Refresh RetroAchievements",
    responses={status.HTTP_404_NOT_FOUND: {}},
)
async def refresh_retro_achievements(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
    incremental: Annotated[
        bool,
        Body(
            description="Whether to only retrieve RetroAchievements progression incrementally.",
            embed=True,
        ),
    ] = False,
) -> None:
    """Refresh RetroAchievements progression data for a user."""
    user = db_user_handler.get_user(id)
    if user:
        _assert_can_manage_user(request, user)
    if not user or not user.ra_username:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User does not have a RetroAchievements username set",
        )

    user_progression = await meta_ra_handler.get_user_progression(
        user.ra_username,
        current_progression=(
            cast(RAUserProgression | None, user.ra_progression) if incremental else None
        ),
    )
    db_user_handler.set_ra_progression(id, user.ra_username, user_progression)
    return None


def _get_manageable_user(request: Request, id: int) -> User:
    """The user with id `id`, if the caller may manage them."""
    user = db_user_handler.get_user(id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    _assert_can_manage_user(request, user)
    return user


# Steam signs the return_to it was given, so the flow's state rides in its query.
STEAM_OPENID_SESSION_KEY: Final = "steam_openid"


def _safe_next_path(next_path: str | None) -> str:
    """`next_path` if it points within RomM, else the app root."""
    # A path from the caller must never become an absolute or protocol-relative
    # URL, or the callback turns into an open redirect.
    if not next_path or not next_path.startswith("/"):
        return "/"
    if next_path.startswith("//") or "\\" in next_path:
        return "/"
    return next_path


@protected_route(
    router.get,
    "/{id}/steam/login",
    [Scope.ME_WRITE],
    summary="Start a Steam sign-in",
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
    },
)
def start_steam_login(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
    next_path: Annotated[
        str | None,
        Query(
            alias="next",
            description="Path within RomM to return to, defaulting to the app root.",
            max_length=TEXT_FIELD_LENGTH,
        ),
    ] = None,
) -> SteamLoginSchema:
    """Where to send the browser to link a user's Steam account."""
    user = _get_manageable_user(request, id)
    if not STEAM_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Set STEAM_API_KEY to import Steam libraries",
        )
    base_url = get_public_base_url()
    if base_url is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Set ROMM_BASE_URL to the address Steam should return to",
        )

    nonce = secrets.token_urlsafe(32)
    request.session[STEAM_OPENID_SESSION_KEY] = {
        "nonce": nonce,
        "user_id": user.id,
        "next": _safe_next_path(next_path),
    }
    return_to = f"{base_url}/api/users/{user.id}/steam/callback?state={nonce}"
    return SteamLoginSchema(
        url=SteamOpenIDService().login_url(return_to=return_to, realm=base_url)
    )


@router.get(
    "/{id}/steam/callback",
    include_in_schema=False,
    response_class=HTMLResponse,
)
def steam_login_return(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> HTMLResponse:
    """Hop from Steam's cross-site redirect to the authenticated completion route."""
    # Strict session cookies are withheld on a navigation Steam started, so the
    # page navigates again itself: that request is same-site and carries them.
    target = f"/api/users/{id}/steam/complete"
    if request.url.query:
        target = f"{target}?{request.url.query}"
    href = html.escape(target, quote=True)
    return HTMLResponse(
        '<!doctype html><meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="0;url={href}">'
        f'<a href="{href}">Continue</a>',
        headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"},
    )


@protected_route(
    router.get,
    "/{id}/steam/complete",
    [Scope.ME_WRITE],
    summary="Finish a Steam sign-in",
    responses={
        status.HTTP_303_SEE_OTHER: {},
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
    },
)
async def finish_steam_login(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
    state: Annotated[str, Query(description="The nonce the sign-in started with.")],
) -> RedirectResponse:
    """Link the Steam account that just signed in, then return to the app."""
    user = _get_manageable_user(request, id)
    pending = request.session.pop(STEAM_OPENID_SESSION_KEY, None)
    destination = _safe_next_path(
        pending.get("next") if isinstance(pending, dict) else None
    )

    def back(error: str | None = None) -> RedirectResponse:
        query = f"?steam_error={quote(error)}" if error else "?steam=linked"
        return RedirectResponse(
            f"{destination}{query}", status_code=status.HTTP_303_SEE_OTHER
        )

    if (
        not isinstance(pending, dict)
        or pending.get("user_id") != user.id
        or not secrets.compare_digest(str(pending.get("nonce", "")), state)
    ):
        return back("This Steam sign-in did not start here")

    # Only Steam's own answer says who signed in; the query alone is forgeable.
    steam_id = await SteamOpenIDService().verify(dict(request.query_params))
    if steam_id is None:
        return back("Steam could not confirm the sign-in")

    try:
        summary = await resolve_steam_account(steam_id)
    except SteamLibraryError as exc:
        return back(str(exc))

    link_steam_profile(user, summary)
    _queue_first_sync(
        SYNC_STEAM_LIBRARIES_TASK, SYNC_STEAM_LIBRARIES_SPEC, user, request.user.id
    )
    return back()


def _queue_first_sync(task_key: str, spec: TaskSpec, user: User, by: int) -> None:
    """Start importing a store library right after the account is linked."""
    if not has_live_worker(QUEUES_BY_NAME[spec.queue_name]):
        log.warning(f"No task worker is running, so {spec.title} waits for a sync")
        return
    enqueue_task(task_key, task_kwargs={"user_id": user.id}, run_by_user_id=by)


@protected_route(
    router.delete,
    "/{id}/steam",
    [Scope.ME_WRITE],
    summary="Unlink a Steam account",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
async def unlink_steam_account(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> UserSchema:
    """Unlink a user's Steam account and forget which games it owns."""
    user = _get_manageable_user(request, id)
    return UserSchema.model_validate(unlink_steam_profile(user))


@protected_route(
    router.get,
    "/{id}/steam/library",
    [Scope.ME_READ],
    summary="List owned Steam apps",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def get_steam_library(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> list[int]:
    """List the Steam app ids a user's linked account owned at its last sync."""
    user = _get_manageable_user(request, id)
    return db_steam_library_handler.get_owned_app_ids(user.id)


@protected_route(
    router.post,
    "/{id}/steam/sync",
    [Scope.ME_WRITE],
    summary="Sync a Steam library",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
        status.HTTP_503_SERVICE_UNAVAILABLE: {},
    },
)
async def sync_steam_account(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> TaskExecutionResponse:
    """Queue an import of the games a user's linked Steam account owns."""
    user = _get_manageable_user(request, id)
    if not STEAM_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Set STEAM_API_KEY to import Steam libraries",
        )
    if not user.steam_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Link a Steam account first",
        )
    assert_task_worker(QUEUES_BY_NAME[SYNC_STEAM_LIBRARIES_SPEC.queue_name], "the sync")

    job = enqueue_task(
        SYNC_STEAM_LIBRARIES_TASK,
        task_kwargs={"user_id": user.id},
        run_by_user_id=request.user.id,
    )
    return build_task_execution_response(
        job, SYNC_STEAM_LIBRARIES_TASK, job.meta["task_name"]
    )


def _store_account_schema(
    user_id: int, storefront: str
) -> StorefrontAccountSchema | None:
    account = db_storefront_library_handler.get_account(user_id, storefront)
    if account is None:
        return None
    return StorefrontAccountSchema(
        storefront=storefront,
        username=account.username,
        owned=len(db_storefront_library_handler.get_owned_app_ids(user_id, storefront)),
        last_synced_at=account.last_synced_at,
    )


def _gog_account_schema(user_id: int) -> StorefrontAccountSchema | None:
    return _store_account_schema(user_id, GOG)


@protected_route(
    router.get,
    "/{id}/gog",
    [Scope.ME_READ],
    summary="Get the linked GOG account",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def get_gog_account(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> StorefrontAccountSchema | None:
    """The user's linked GOG account and how many games it owned at its last sync."""
    user = _get_manageable_user(request, id)
    return _gog_account_schema(user.id)


def _steam_account_schema(user: User) -> StorefrontAccountSchema | None:
    if not user.steam_id:
        return None
    account = db_storefront_library_handler.get_account(user.id, STEAM)
    return StorefrontAccountSchema(
        storefront=STEAM,
        username=user.steam_persona_name or "",
        owned=len(db_steam_library_handler.get_owned_app_ids(user.id)),
        last_synced_at=account.last_synced_at if account else None,
    )


@protected_route(
    router.get,
    "/{id}/storefronts",
    [Scope.ME_READ],
    summary="List the linked store accounts",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def get_storefront_accounts(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> list[StorefrontAccountSchema]:
    """Every store account the user linked, with its game count and last sync."""
    user = _get_manageable_user(request, id)
    accounts = [
        _steam_account_schema(user),
        _gog_account_schema(user.id),
        _store_account_schema(user.id, EPIC),
        _store_account_schema(user.id, XBOX),
        _store_account_schema(user.id, BATTLENET),
        _store_account_schema(user.id, EA),
        _store_account_schema(user.id, UBISOFT),
    ]
    return [account for account in accounts if account is not None]


SHOWCASE_COVERS_PER_STORE: Final = 12


@protected_route(
    router.get,
    "/{id}/storefronts/showcase",
    [Scope.ME_READ],
    summary="List the stores that own the user's games",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def get_storefront_showcases(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> list[StorefrontShowcaseSchema]:
    """Every store that owns some of the user's games, and their VR games, each with
    covers no other entry shows."""
    user = _get_manageable_user(request, id)
    return [
        StorefrontShowcaseSchema(**showcase._asdict())
        for showcase in db_storefront_library_handler.get_showcases(
            user.id, SHOWCASE_COVERS_PER_STORE, load_storefront_rules().tag_vr
        )
    ]


@protected_route(
    router.get,
    "/{id}/gog/login",
    [Scope.ME_WRITE],
    summary="Start a GOG sign-in",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def start_gog_login(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> StorefrontLoginSchema:
    """Where the user signs in to GOG; it ends on an address to paste back."""
    _get_manageable_user(request, id)
    return StorefrontLoginSchema(url=gog_login_url())


@protected_route(
    router.post,
    "/{id}/gog",
    [Scope.ME_WRITE],
    summary="Link a GOG account",
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
    },
)
async def link_gog(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
    address: Annotated[
        str,
        Body(
            embed=True,
            max_length=4096,
            description="The address GOG's sign-in ended on, or its code.",
        ),
    ],
) -> StorefrontAccountSchema:
    """Finish a GOG sign-in with the address it ended on."""
    user = _get_manageable_user(request, id)
    try:
        await link_gog_account(user, address)
    except GogLibraryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    _queue_first_sync(
        SYNC_GOG_LIBRARIES_TASK, SYNC_GOG_LIBRARIES_SPEC, user, request.user.id
    )
    schema = _gog_account_schema(user.id)
    assert schema is not None
    return schema


@protected_route(
    router.delete,
    "/{id}/gog",
    [Scope.ME_WRITE],
    summary="Unlink a GOG account",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def unlink_gog(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> None:
    """Unlink a user's GOG account and forget which games it owns."""
    user = _get_manageable_user(request, id)
    unlink_gog_account(user)


@protected_route(
    router.post,
    "/{id}/gog/sync",
    [Scope.ME_WRITE],
    summary="Sync a GOG library",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
        status.HTTP_503_SERVICE_UNAVAILABLE: {},
    },
)
async def sync_gog(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> TaskExecutionResponse:
    """Queue an import of the games a user's linked GOG account owns."""
    user = _get_manageable_user(request, id)
    if db_storefront_library_handler.get_account(user.id, GOG) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Link a GOG account first",
        )
    assert_task_worker(QUEUES_BY_NAME[SYNC_GOG_LIBRARIES_SPEC.queue_name], "the sync")
    job = enqueue_task(
        SYNC_GOG_LIBRARIES_TASK,
        task_kwargs={"user_id": user.id},
        run_by_user_id=request.user.id,
    )
    return build_task_execution_response(
        job, SYNC_GOG_LIBRARIES_TASK, job.meta["task_name"]
    )


@protected_route(
    router.get,
    "/{id}/epic",
    [Scope.ME_READ],
    summary="Get the linked Epic Games account",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def get_epic_account(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> StorefrontAccountSchema | None:
    """The user's linked Epic account and how many games it owned at its last sync."""
    user = _get_manageable_user(request, id)
    return _store_account_schema(user.id, EPIC)


@protected_route(
    router.get,
    "/{id}/epic/login",
    [Scope.ME_WRITE],
    summary="Start an Epic Games sign-in",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def start_epic_login(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> StorefrontLoginSchema:
    """Where the user signs in to Epic; it ends on a page whose text is pasted back."""
    _get_manageable_user(request, id)
    return StorefrontLoginSchema(url=EPIC_LOGIN_URL)


@protected_route(
    router.post,
    "/{id}/epic",
    [Scope.ME_WRITE],
    summary="Link an Epic Games account",
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
    },
)
async def link_epic(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
    code: Annotated[
        str,
        Body(
            embed=True,
            max_length=4096,
            description="The text Epic's sign-in ended on, or its authorization code.",
        ),
    ],
) -> StorefrontAccountSchema:
    """Finish an Epic sign-in with the code it ended on."""
    user = _get_manageable_user(request, id)
    try:
        await link_epic_account(user, code)
    except EpicLibraryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    _queue_first_sync(
        SYNC_EPIC_LIBRARIES_TASK, SYNC_EPIC_LIBRARIES_SPEC, user, request.user.id
    )
    schema = _store_account_schema(user.id, EPIC)
    assert schema is not None
    return schema


@protected_route(
    router.delete,
    "/{id}/epic",
    [Scope.ME_WRITE],
    summary="Unlink an Epic Games account",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def unlink_epic(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> None:
    """Unlink a user's Epic account and forget which games it owns."""
    user = _get_manageable_user(request, id)
    unlink_epic_account(user)


@protected_route(
    router.post,
    "/{id}/epic/sync",
    [Scope.ME_WRITE],
    summary="Sync an Epic Games library",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
        status.HTTP_503_SERVICE_UNAVAILABLE: {},
    },
)
async def sync_epic(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> TaskExecutionResponse:
    """Queue an import of the games a user's linked Epic account owns."""
    user = _get_manageable_user(request, id)
    if db_storefront_library_handler.get_account(user.id, EPIC) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Link an Epic Games account first",
        )
    assert_task_worker(QUEUES_BY_NAME[SYNC_EPIC_LIBRARIES_SPEC.queue_name], "the sync")
    job = enqueue_task(
        SYNC_EPIC_LIBRARIES_TASK,
        task_kwargs={"user_id": user.id},
        run_by_user_id=request.user.id,
    )
    return build_task_execution_response(
        job, SYNC_EPIC_LIBRARIES_TASK, job.meta["task_name"]
    )


@protected_route(
    router.get,
    "/{id}/xbox",
    [Scope.ME_READ],
    summary="Get the linked Xbox account",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def get_xbox_account(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> StorefrontAccountSchema | None:
    """The user's linked Xbox account and its PC games at the last sync."""
    user = _get_manageable_user(request, id)
    return _store_account_schema(user.id, XBOX)


@protected_route(
    router.get,
    "/{id}/xbox/login",
    [Scope.ME_WRITE],
    summary="Start an Xbox sign-in",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def start_xbox_login(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> StorefrontLoginSchema:
    """Where the user signs in to Microsoft; it ends on an address to paste back."""
    _get_manageable_user(request, id)
    return StorefrontLoginSchema(url=xbox_login_url())


@protected_route(
    router.post,
    "/{id}/xbox",
    [Scope.ME_WRITE],
    summary="Link an Xbox account",
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
    },
)
async def link_xbox(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
    code: Annotated[
        str,
        Body(
            embed=True,
            max_length=4096,
            description="The address Microsoft's sign-in ended on, or its code.",
        ),
    ],
) -> StorefrontAccountSchema:
    """Finish a Microsoft sign-in with the address it ended on."""
    user = _get_manageable_user(request, id)
    try:
        await link_xbox_account(user, code)
    except XboxLibraryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    _queue_first_sync(
        SYNC_XBOX_LIBRARIES_TASK, SYNC_XBOX_LIBRARIES_SPEC, user, request.user.id
    )
    schema = _store_account_schema(user.id, XBOX)
    assert schema is not None
    return schema


@protected_route(
    router.delete,
    "/{id}/xbox",
    [Scope.ME_WRITE],
    summary="Unlink an Xbox account",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def unlink_xbox(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> None:
    """Unlink a user's Xbox account and forget which games it played."""
    user = _get_manageable_user(request, id)
    unlink_xbox_account(user)


@protected_route(
    router.post,
    "/{id}/xbox/sync",
    [Scope.ME_WRITE],
    summary="Sync an Xbox library",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
        status.HTTP_503_SERVICE_UNAVAILABLE: {},
    },
)
async def sync_xbox(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> TaskExecutionResponse:
    """Queue an import of the PC games a user's linked Xbox account played."""
    user = _get_manageable_user(request, id)
    if db_storefront_library_handler.get_account(user.id, XBOX) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Link an Xbox account first",
        )
    assert_task_worker(QUEUES_BY_NAME[SYNC_XBOX_LIBRARIES_SPEC.queue_name], "the sync")
    job = enqueue_task(
        SYNC_XBOX_LIBRARIES_TASK,
        task_kwargs={"user_id": user.id},
        run_by_user_id=request.user.id,
    )
    return build_task_execution_response(
        job, SYNC_XBOX_LIBRARIES_TASK, job.meta["task_name"]
    )


@protected_route(
    router.get,
    "/{id}/battlenet",
    [Scope.ME_READ],
    summary="Get the linked Battle.net account",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def get_battlenet_account(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> StorefrontAccountSchema | None:
    """The user's linked Battle.net account and its games at the last sync."""
    user = _get_manageable_user(request, id)
    return _store_account_schema(user.id, BATTLENET)


@protected_route(
    router.post,
    "/{id}/battlenet",
    [Scope.ME_WRITE],
    summary="Link a Battle.net account",
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
    },
)
async def link_battlenet(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
    pasted: Annotated[
        str,
        Body(
            embed=True,
            max_length=262144,
            description=(
                "The BA-tassadar login cookie, or the game list "
                "account.battle.net/api/games-and-subs shows."
            ),
        ),
    ],
) -> StorefrontAccountSchema:
    """Link Battle.net from a login cookie RomM keeps, or a game list it imports once."""
    user = _get_manageable_user(request, id)
    try:
        await link_battlenet_account(user, pasted)
    except BattlenetLibraryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    _queue_first_sync(
        SYNC_BATTLENET_LIBRARIES_TASK,
        SYNC_BATTLENET_LIBRARIES_SPEC,
        user,
        request.user.id,
    )
    schema = _store_account_schema(user.id, BATTLENET)
    assert schema is not None
    return schema


@protected_route(
    router.delete,
    "/{id}/battlenet",
    [Scope.ME_WRITE],
    summary="Unlink a Battle.net account",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def unlink_battlenet(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> None:
    """Unlink a user's Battle.net account and forget which games it owns."""
    user = _get_manageable_user(request, id)
    unlink_battlenet_account(user)


@protected_route(
    router.post,
    "/{id}/battlenet/sync",
    [Scope.ME_WRITE],
    summary="Sync a Battle.net library",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
        status.HTTP_503_SERVICE_UNAVAILABLE: {},
    },
)
async def sync_battlenet(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> TaskExecutionResponse:
    """Queue an import of the games a user's linked Battle.net account owns."""
    user = _get_manageable_user(request, id)
    if db_storefront_library_handler.get_account(user.id, BATTLENET) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Link a Battle.net account first",
        )
    assert_task_worker(
        QUEUES_BY_NAME[SYNC_BATTLENET_LIBRARIES_SPEC.queue_name], "the sync"
    )
    job = enqueue_task(
        SYNC_BATTLENET_LIBRARIES_TASK,
        task_kwargs={"user_id": user.id},
        run_by_user_id=request.user.id,
    )
    return build_task_execution_response(
        job, SYNC_BATTLENET_LIBRARIES_TASK, job.meta["task_name"]
    )


@protected_route(
    router.get,
    "/{id}/ea",
    [Scope.ME_READ],
    summary="Get the linked EA account",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def get_ea_account(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> StorefrontAccountSchema | None:
    """The user's linked EA account and its games at the last sync."""
    user = _get_manageable_user(request, id)
    return _store_account_schema(user.id, EA)


@protected_route(
    router.post,
    "/{id}/ea",
    [Scope.ME_WRITE],
    summary="Link a EA account",
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
    },
)
async def link_ea(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
    pasted: Annotated[
        str,
        Body(
            embed=True,
            max_length=262144,
            description=(
                "The remid login cookie from accounts.ea.com, or a cookie line holding it."
            ),
        ),
    ],
) -> StorefrontAccountSchema:
    """Link EA from a login cookie RomM keeps and renews."""
    user = _get_manageable_user(request, id)
    try:
        await link_ea_account(user, pasted)
    except EaLibraryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    _queue_first_sync(
        SYNC_EA_LIBRARIES_TASK,
        SYNC_EA_LIBRARIES_SPEC,
        user,
        request.user.id,
    )
    schema = _store_account_schema(user.id, EA)
    assert schema is not None
    return schema


@protected_route(
    router.delete,
    "/{id}/ea",
    [Scope.ME_WRITE],
    summary="Unlink a EA account",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def unlink_ea(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> None:
    """Unlink a user's EA account and forget which games it owns."""
    user = _get_manageable_user(request, id)
    unlink_ea_account(user)


@protected_route(
    router.post,
    "/{id}/ea/sync",
    [Scope.ME_WRITE],
    summary="Sync a EA library",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
        status.HTTP_503_SERVICE_UNAVAILABLE: {},
    },
)
async def sync_ea(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> TaskExecutionResponse:
    """Queue an import of the games a user's linked EA account owns."""
    user = _get_manageable_user(request, id)
    if db_storefront_library_handler.get_account(user.id, EA) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Link a EA account first",
        )
    assert_task_worker(QUEUES_BY_NAME[SYNC_EA_LIBRARIES_SPEC.queue_name], "the sync")
    job = enqueue_task(
        SYNC_EA_LIBRARIES_TASK,
        task_kwargs={"user_id": user.id},
        run_by_user_id=request.user.id,
    )
    return build_task_execution_response(
        job, SYNC_EA_LIBRARIES_TASK, job.meta["task_name"]
    )


@protected_route(
    router.get,
    "/{id}/ubisoft",
    [Scope.ME_READ],
    summary="Get the linked Ubisoft account",
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def get_ubisoft_account(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> StorefrontAccountSchema | None:
    """The user's linked Ubisoft account and its games at the last sync."""
    user = _get_manageable_user(request, id)
    return _store_account_schema(user.id, UBISOFT)


@protected_route(
    router.post,
    "/{id}/ubisoft",
    [Scope.ME_WRITE],
    summary="Link a Ubisoft account",
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
    },
)
async def link_ubisoft(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
    pasted: Annotated[
        str,
        Body(
            embed=True,
            max_length=262144,
            description=(
                "The PRODrememberMe value ubisoft.com keeps in local storage, or its rememberMeTicket."
            ),
        ),
    ],
) -> StorefrontAccountSchema:
    """Link Ubisoft from a remember-me ticket RomM keeps and renews."""
    user = _get_manageable_user(request, id)
    try:
        await link_ubisoft_account(user, pasted)
    except UbisoftLibraryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    _queue_first_sync(
        SYNC_UBISOFT_LIBRARIES_TASK,
        SYNC_UBISOFT_LIBRARIES_SPEC,
        user,
        request.user.id,
    )
    schema = _store_account_schema(user.id, UBISOFT)
    assert schema is not None
    return schema


@protected_route(
    router.delete,
    "/{id}/ubisoft",
    [Scope.ME_WRITE],
    summary="Unlink a Ubisoft account",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_403_FORBIDDEN: {}, status.HTTP_404_NOT_FOUND: {}},
)
def unlink_ubisoft(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> None:
    """Unlink a user's Ubisoft account and forget which games it owns."""
    user = _get_manageable_user(request, id)
    unlink_ubisoft_account(user)


@protected_route(
    router.post,
    "/{id}/ubisoft/sync",
    [Scope.ME_WRITE],
    summary="Sync a Ubisoft library",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_400_BAD_REQUEST: {},
        status.HTTP_403_FORBIDDEN: {},
        status.HTTP_404_NOT_FOUND: {},
        status.HTTP_503_SERVICE_UNAVAILABLE: {},
    },
)
async def sync_ubisoft(
    request: Request,
    id: Annotated[int, PathVar(description="User internal id.", ge=1)],
) -> TaskExecutionResponse:
    """Queue an import of the games a user's linked Ubisoft account owns."""
    user = _get_manageable_user(request, id)
    if db_storefront_library_handler.get_account(user.id, UBISOFT) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Link a Ubisoft account first",
        )
    assert_task_worker(
        QUEUES_BY_NAME[SYNC_UBISOFT_LIBRARIES_SPEC.queue_name], "the sync"
    )
    job = enqueue_task(
        SYNC_UBISOFT_LIBRARIES_TASK,
        task_kwargs={"user_id": user.id},
        run_by_user_id=request.user.id,
    )
    return build_task_execution_response(
        job, SYNC_UBISOFT_LIBRARIES_TASK, job.meta["task_name"]
    )
