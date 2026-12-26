from __future__ import annotations

import hashlib
import json
import os
from functools import lru_cache
from urllib.parse import urlsplit

from authlib.integrations.starlette_client import OAuth
from fastapi import HTTPException


OIDC_SESSION_PREFIX = "oidc."


class OIDCConfigurationError(HTTPException):
    def __init__(self, variable: str, reason: str):
        super().__init__(503, f"{variable}: {reason}")


def oidc_enabled() -> bool:
    return bool(os.getenv("ALIASARR_OIDC_ISSUER"))


def oidc_owner_sub() -> str | None:
    return os.getenv("ALIASARR_OIDC_OWNER_SUB") or None


@lru_cache(maxsize=4)
def _string_mapping(variable: str, raw: str, *, allow_empty: bool = False) -> dict[str, str]:
    try:
        mapping = json.loads(raw)
    except ValueError as exc:
        raise OIDCConfigurationError(variable, "expected a JSON object") from exc
    if not isinstance(mapping, dict) or (not mapping and not allow_empty) or not all(
        key and isinstance(value, str) and value for key, value in mapping.items()
    ):
        raise OIDCConfigurationError(variable, "expected a JSON object with non-empty string keys and values")
    return mapping


def oidc_users() -> dict[str, str]:
    variable = "ALIASARR_OIDC_USERS"
    owner_sub = oidc_owner_sub()
    users = _string_mapping(
        variable, os.getenv(variable, "{}" if owner_sub else ""), allow_empty=owner_sub is not None,
    )
    if owner_sub in users:
        raise OIDCConfigurationError(variable, "owner subject is configured separately in ALIASARR_OIDC_OWNER_SUB")
    if len(users) != len(set(users.values())):
        raise OIDCConfigurationError(variable, "subjects must map to distinct users")
    return users


def oidc_identity_for(user) -> tuple[str, str] | None:
    if not oidc_enabled():
        return None
    if user.is_owner:
        subject = oidc_owner_sub()
    else:
        subject = next((sub for sub, username in oidc_users().items() if username == user.username), None)
    return (os.environ["ALIASARR_OIDC_ISSUER"], subject) if subject is not None else None


def oidc_manages(user) -> bool:
    return oidc_identity_for(user) is not None and not user.is_owner


def oidc_session_prefix(identity: tuple[str, str]) -> str:
    digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    return f"{OIDC_SESSION_PREFIX}{digest}."


_ROLE_PRIORITY = ("admin", "moderator", "user", "viewer")


def oidc_group_roles() -> dict[str, str]:
    variable = "ALIASARR_OIDC_GROUP_ROLES"
    mapping = _string_mapping(variable, os.getenv(variable, ""), allow_empty=True)
    if not set(mapping.values()).issubset(_ROLE_PRIORITY):
        raise OIDCConfigurationError(variable, "unknown role")
    return mapping


def oidc_role(claims: dict, mapping: dict[str, str]) -> str | None:
    groups = claims.get(os.getenv("ALIASARR_OIDC_GROUPS_CLAIM", "groups"))
    if not isinstance(groups, list) or not all(isinstance(group, str) for group in groups):
        return None
    roles = {mapping.get(group) for group in groups}
    return next((role for role in _ROLE_PRIORITY if role in roles), None)


@lru_cache(maxsize=1)
def _client(issuer: str, client_id: str, client_secret: str, scope: str, auth_method: str):
    oauth = OAuth()
    return oauth.register(
        "oidc",
        client_id=client_id,
        client_secret=client_secret,
        server_metadata_url=issuer.rstrip("/") + "/.well-known/openid-configuration",
        client_kwargs={
            "scope": scope,
            "code_challenge_method": "S256",
            "token_endpoint_auth_method": auth_method,
        },
    )


def _https_url(value: str, *, allow_query: bool = False) -> bool:
    if not isinstance(value, str):
        return False
    try:
        url = urlsplit(value)
    except ValueError:
        return False
    return url.scheme == "https" and bool(url.hostname) and not (
        url.username or url.password or url.fragment or (url.query and not allow_query)
    )


def oidc_settings():
    if not oidc_enabled():
        raise HTTPException(404, "OIDC is disabled")
    issuer = os.environ["ALIASARR_OIDC_ISSUER"]
    client_id = os.getenv("ALIASARR_OIDC_CLIENT_ID", "")
    client_secret = os.getenv("ALIASARR_OIDC_CLIENT_SECRET", "")
    redirect_uri = os.getenv("ALIASARR_OIDC_REDIRECT_URI", "")
    auth_method = os.getenv("ALIASARR_OIDC_TOKEN_AUTH_METHOD", "client_secret_basic")
    session_secret = os.getenv("ALIASARR_OIDC_SESSION_SECRET", "")
    if session_secret and len(session_secret) < 32:
        raise OIDCConfigurationError("ALIASARR_OIDC_SESSION_SECRET", "expected at least 32 characters")
    if auth_method not in {"client_secret_basic", "client_secret_post", "none"}:
        raise OIDCConfigurationError("ALIASARR_OIDC_TOKEN_AUTH_METHOD", "unsupported authentication method")
    if not _https_url(issuer):
        raise OIDCConfigurationError("ALIASARR_OIDC_ISSUER", "expected an HTTPS issuer URL")
    if not _https_url(redirect_uri):
        raise OIDCConfigurationError("ALIASARR_OIDC_REDIRECT_URI", "expected an HTTPS callback URL")
    if not client_id:
        raise OIDCConfigurationError("ALIASARR_OIDC_CLIENT_ID", "client ID is required")
    if not client_secret and auth_method != "none":
        raise OIDCConfigurationError("ALIASARR_OIDC_CLIENT_SECRET", "client secret is required")
    oidc_users()
    default_scope = "groups" if oidc_group_roles() else ""
    scopes = os.getenv("ALIASARR_OIDC_SCOPES", default_scope).split()
    scope = " ".join(dict.fromkeys(["openid", *scopes]))
    return issuer, redirect_uri, _client(issuer, client_id, client_secret, scope, auth_method)


async def verify_discovery(client, issuer: str) -> None:
    metadata = await client.load_server_metadata()
    endpoints = ("authorization_endpoint", "token_endpoint", "jwks_uri")
    if metadata.get("issuer") != issuer or not all(_https_url(metadata.get(key, ""), allow_query=True) for key in endpoints):
        raise HTTPException(502, "Invalid OIDC discovery metadata")
