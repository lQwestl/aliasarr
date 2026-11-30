from __future__ import annotations

import json
import os
from functools import lru_cache
from urllib.parse import urlsplit

from authlib.integrations.starlette_client import OAuth
from fastapi import HTTPException


OIDC_SESSION_PREFIX = "oidc."


def oidc_enabled() -> bool:
    return bool(os.getenv("ALIASARR_OIDC_ISSUER"))


@lru_cache(maxsize=4)
def _string_mapping(raw: str) -> dict[str, str]:
    try:
        mapping = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(503, "Invalid OIDC mapping") from exc
    if not isinstance(mapping, dict) or not mapping or not all(
        key and isinstance(value, str) and value for key, value in mapping.items()
    ):
        raise HTTPException(503, "Invalid OIDC mapping")
    return mapping


def oidc_users() -> dict[str, str]:
    users = _string_mapping(os.getenv("ALIASARR_OIDC_USERS", ""))
    if len(users) != len(set(users.values())):
        raise HTTPException(503, "OIDC subjects must map to distinct users")
    return users


def oidc_manages(user) -> bool:
    return oidc_enabled() and not user.is_owner and user.username in oidc_users().values()


_ROLE_PRIORITY = ("admin", "moderator", "user", "viewer")


def oidc_role(groups) -> str | None:
    mapping = _string_mapping(os.getenv("ALIASARR_OIDC_GROUP_ROLES", ""))
    if not set(mapping.values()).issubset(_ROLE_PRIORITY):
        raise HTTPException(503, "Invalid OIDC role mapping")
    if not isinstance(groups, list) or not all(isinstance(group, str) for group in groups):
        return None
    roles = {mapping.get(group) for group in groups}
    return next((role for role in _ROLE_PRIORITY if role in roles), None)


@lru_cache(maxsize=1)
def _client(issuer: str, client_id: str, client_secret: str):
    oauth = OAuth()
    return oauth.register(
        "dex",
        client_id=client_id,
        client_secret=client_secret,
        server_metadata_url=issuer.rstrip("/") + "/.well-known/openid-configuration",
        client_kwargs={"scope": "openid groups", "code_challenge_method": "S256"},
    )


def _https_url(value: str) -> bool:
    if not isinstance(value, str):
        return False
    try:
        url = urlsplit(value)
    except ValueError:
        return False
    return url.scheme == "https" and bool(url.hostname) and not (
        url.username or url.password or url.query or url.fragment
    )


def oidc_settings():
    if not oidc_enabled():
        raise HTTPException(404, "OIDC is disabled")
    issuer = os.environ["ALIASARR_OIDC_ISSUER"]
    client_id = os.getenv("ALIASARR_OIDC_CLIENT_ID", "")
    client_secret = os.getenv("ALIASARR_OIDC_CLIENT_SECRET", "")
    redirect_uri = os.getenv("ALIASARR_OIDC_REDIRECT_URI", "")
    if not (_https_url(issuer) and _https_url(redirect_uri) and client_id and client_secret):
        raise HTTPException(503, "OIDC configuration is incomplete")
    return issuer, redirect_uri, _client(issuer, client_id, client_secret)


async def verify_discovery(client, issuer: str) -> None:
    metadata = await client.load_server_metadata()
    endpoints = ("authorization_endpoint", "token_endpoint", "jwks_uri")
    if metadata.get("issuer") != issuer or not all(_https_url(metadata.get(key, "")) for key in endpoints):
        raise HTTPException(502, "Invalid OIDC discovery metadata")
