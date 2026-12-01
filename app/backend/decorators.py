import logging
import os
import time
import uuid
from functools import wraps
from typing import Any, Callable, TypeVar, cast

from quart import abort, current_app, jsonify, request

from config import CONFIG_AUTH_CLIENT, CONFIG_SEARCH_CLIENT
from core.authentication import AuthError
from core.effective_access import resolve_effective_access
from core.licensing import load_verification_keys
from error import error_response
from mongo_table_connecters.data_group import get_data_group_by_id
from mongo_table_connecters.license_seats import has_named_seat
from mongo_table_connecters.license_settings import get_license_status
from mongo_table_connecters.teams import get_team_by_id
from mongo_table_connecters.users import get_user_by_ad_email, get_user_by_id

_LICENSE_ACCESS_CACHE: tuple[float, dict[str, Any]] | None = None


def invalidate_license_access_cache() -> None:
    """Clear the short-lived commercial-license cache after license changes."""

    global _LICENSE_ACCESS_CACHE
    _LICENSE_ACCESS_CACHE = None


def _license_access_status(verification_directory: str) -> dict[str, Any]:
    global _LICENSE_ACCESS_CACHE
    now = time.monotonic()
    if _LICENSE_ACCESS_CACHE and _LICENSE_ACCESS_CACHE[0] > now:
        return _LICENSE_ACCESS_CACHE[1]
    status = get_license_status(load_verification_keys(verification_directory))
    _LICENSE_ACCESS_CACHE = (now + 5.0, status)
    return status


def _authentication_error_response(error: AuthError):
    """Return a safe JSON response for API authentication failures."""
    try:
        status_code = int(error.status_code)
    except (TypeError, ValueError):
        status_code = 401
    if status_code < 400 or status_code > 599:
        status_code = 401

    if status_code == 401:
        message = "Your session has expired or is invalid. Please sign in again."
        code = "authentication_required"
    elif status_code == 403:
        message = "You do not have permission to access this resource."
        code = "access_denied"
    else:
        message = "Authentication could not be completed. Please try again."
        code = "authentication_failed"
    return jsonify({"error": message, "code": code}), status_code


def _named_seat_access_error(auth_claims: dict[str, Any]):
    verification_directory = os.getenv("NEXORA_LICENSE_PUBLIC_KEY_DIR")
    if not verification_directory:
        return None
    status = _license_access_status(verification_directory)
    if status.get("source") != "license" or status.get("status") not in {"active", "grace"}:
        return None
    application_user_id = str(auth_claims.get("application_user_id") or "").strip()
    if not application_user_id:
        username = auth_claims.get("preferred_username") or auth_claims.get("email") or auth_claims.get("upn")
        user = get_user_by_ad_email(str(username)) if username else None
        application_user_id = str((user or {}).get("_id") or "")
    if application_user_id and has_named_seat(application_user_id):
        return None
    return jsonify({
        "error": "An InsightSphere Named User license has not been assigned to this account.",
        "code": "named_user_seat_required",
    }), 403


def _content_access_claims(path: str, auth_claims: dict[str, Any]) -> dict[str, Any]:
    """Add validated application Data Group claims for Team-scoped content paths."""
    normalized_path = str(path or "").replace("|", "/").lstrip("/")
    team_id = normalized_path.split("/", 1)[0]
    try:
        uuid.UUID(team_id)
    except (ValueError, TypeError, AttributeError):
        return auth_claims
    team = get_team_by_id(team_id) if team_id else None
    if not team:
        return auth_claims

    application_user_id = str(auth_claims.get("application_user_id") or "").strip()
    username = auth_claims.get("preferred_username") or auth_claims.get("email") or auth_claims.get("upn")
    user = get_user_by_id(application_user_id) if application_user_id else (
        get_user_by_ad_email(str(username)) if username else None
    )
    data_groups = [
        get_data_group_by_id(str(group_id))
        for group_id in (team.get("data_group_id") or [])
    ]
    access = resolve_effective_access(
        user=user,
        team=team,
        data_groups=data_groups,
    )
    trusted_claims = dict(auth_claims)
    trusted_claims["team_id"] = access.team_id
    trusted_claims["data_groups_id"] = [item.id for item in access.data_groups]
    trusted_claims["selected_scopes"] = []
    trusted_claims["application_user_id"] = access.user_id
    return trusted_claims


def authenticated_path(route_fn: Callable[[str, dict[str, Any]], Any]):
    """
    Decorator for routes that request a specific file that might require access control enforcement
    """

    @wraps(route_fn)
    async def auth_handler(path=""):
        # If authentication is enabled, validate the user can access the file
        if "|" in path:
            path = path.replace("|","/")
        auth_helper = current_app.config[CONFIG_AUTH_CLIENT]
        search_client = current_app.config[CONFIG_SEARCH_CLIENT]
        authorized = False
        try:
            auth_claims = await auth_helper.get_auth_claims_if_enabled(request.headers)
            if getattr(auth_helper, "require_access_control", False):
                auth_claims = _content_access_claims(path, auth_claims)
            authorized = await auth_helper.check_path_auth(path, auth_claims, search_client)
        except AuthError as error:
            return _authentication_error_response(error)
        except Exception as error:
            logging.exception("Problem checking path auth %s", error)
            return error_response(error, route="/content")

        if not authorized:
            abort(403)

        return await route_fn(path, auth_claims)

    return auth_handler


_C = TypeVar("_C", bound=Callable[..., Any])


def authenticated(route_fn: _C) -> _C:
    """
    Decorator for routes that might require access control. Unpacks Authorization header information into an auth_claims dictionary
    """

    @wraps(route_fn)
    async def auth_handler(*args, **kwargs):
        auth_helper = current_app.config[CONFIG_AUTH_CLIENT]
        try:
            auth_claims = await auth_helper.get_auth_claims_if_enabled(request.headers)
        except AuthError as error:
            return _authentication_error_response(error)

        seat_error = _named_seat_access_error(auth_claims)
        if seat_error:
            return seat_error

        return await route_fn(auth_claims, *args, **kwargs)

    return cast(_C, auth_handler)
