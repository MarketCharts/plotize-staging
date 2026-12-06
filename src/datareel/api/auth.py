"""Trusted principals and bounded Supabase asymmetric JWT verification."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import UUID

import httpx
import jwt
from fastapi import Depends, Request

from .config import ApiSettings
from .errors import DataReelApiError


@dataclass(frozen=True)
class Principal:
    """Application identity established by trusted server code, never a user hint."""

    user_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.user_id, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9:_-]{0,127}", self.user_id
        ):
            raise ValueError("Principal requires a nonempty, bounded user identifier")


LOCAL_PRINCIPAL = Principal("local-single-user")


def _unauthenticated() -> DataReelApiError:
    return DataReelApiError(
        status=401, code="authentication_required", title="Authentication required",
        detail="Sign in to continue.",
    )


class SupabaseJwtVerifier:
    """Use PyJWT for cryptography; cache only bounded trusted JWKS documents.

    Unknown key IDs may refresh once per ten seconds, not once per attacker token.
    No token-provided URL, symmetric key, stale-key grace or identity fallback.
    """

    def __init__(
        self, settings: ApiSettings, *, transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        settings.validate_hosted_auth()
        self.settings = settings
        self.transport = transport
        self.clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._expires = 0.0
        self._last_attempt = float("-inf")
        self._lock = Lock()

    def _key(self, kid: str) -> jwt.PyJWK:
        with self._lock:
            now = self.clock()
            if now < self._expires and kid in self._keys:
                return self._keys[kid]
            if now - self._last_attempt < 10:
                raise _unauthenticated()
            self._last_attempt = now
            try:
                with (
                    httpx.Client(
                        transport=self.transport, timeout=5, follow_redirects=False,
                        trust_env=False,
                    ) as client,
                    client.stream("GET", self.settings.auth_jwks_url) as response,
                ):
                    response.raise_for_status()
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        data.extend(chunk)
                        if len(data) > 65_536:
                            raise ValueError("JWKS exceeds its bound")
                document = json.loads(data)
                keys = document["keys"]
                if not isinstance(keys, list) or not 1 <= len(keys) <= 16:
                    raise ValueError("Invalid JWKS key set")
                parsed = {}
                for key in keys:
                    if key.get("alg") not in {"ES256", "RS256"}:
                        continue
                    if key.get("use", "sig") != "sig" or "d" in key:
                        continue
                    key_id = key["kid"]
                    if not isinstance(key_id, str) or not 1 <= len(key_id) <= 128:
                        raise ValueError("Invalid key ID")
                    if key_id in parsed:
                        raise ValueError("Duplicate key ID")
                    parsed[key_id] = jwt.PyJWK.from_dict(key)
                self._keys = parsed
                self._expires = now + self.settings.auth_jwks_cache_seconds
            except (
                httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError,
                jwt.PyJWTError,
            ):
                raise _unauthenticated() from None
            if kid not in self._keys:
                raise _unauthenticated()
            return self._keys[kid]

    def verify(self, token: str) -> Principal:
        try:
            if len(token) > 16_384:
                raise ValueError("Oversized token")
            header = jwt.get_unverified_header(token)
            algorithm, kid = header.get("alg"), header.get("kid")
            if algorithm not in {"ES256", "RS256"} or not isinstance(kid, str):
                raise ValueError("Unsupported token")
            if not 1 <= len(kid) <= 128 or header.get("crit"):
                raise ValueError("Unsupported header")
            key = self._key(kid)
            if key.algorithm_name != algorithm:
                raise ValueError("Key/algorithm mismatch")
            claims = jwt.decode(
                token, key.key, algorithms=[algorithm],
                issuer=self.settings.auth_issuer,
                audience=self.settings.auth_audience,
                options={"require": ["sub", "exp", "iat", "iss", "aud"]},
            )
            subject = str(UUID(claims["sub"]))
            if claims.get("role") != "authenticated" or claims.get("is_anonymous"):
                raise ValueError("Not an authenticated user")
            return Principal(subject)
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError, KeyError):
            raise _unauthenticated() from None


def get_principal(request: Request) -> Principal:
    """Authenticate direct API requests independently from the Next.js proxy."""
    if request.app.state.settings.runtime_mode == "local":
        return LOCAL_PRINCIPAL
    cached = getattr(request.state, "verified_principal", None)
    if isinstance(cached, Principal):
        return cached
    headers = request.headers.getlist("authorization")
    if len(headers) != 1:
        raise _unauthenticated()
    scheme, _, token = headers[0].partition(" ")
    if scheme.lower() != "bearer" or not token or token.strip() != token:
        raise _unauthenticated()
    verifier = getattr(request.app.state, "jwt_verifier", None)
    if verifier is None:
        verifier = SupabaseJwtVerifier(request.app.state.settings)
        request.app.state.jwt_verifier = verifier
    principal = verifier.verify(token)
    _require_staging_member(request, principal)
    return principal


def _require_staging_member(request: Request, principal: Principal) -> None:
    settings = request.app.state.settings
    if (
        settings.environment == "staging"
        and principal.user_id not in settings.staging_users
    ):
        raise DataReelApiError(
            status=403, code="staging_access_denied", title="Staging access denied",
            detail="This account is not approved for staging.",
        )


def require_principal(
    request: Request,
    principal: Annotated[Principal, Depends(get_principal)],
) -> Principal:
    """Validate even trusted overrides; no hosted-to-local identity fallback."""
    if not isinstance(principal, Principal):
        raise _unauthenticated()
    if request.app.state.settings.runtime_mode == "hosted" and (
        principal == LOCAL_PRINCIPAL
    ):
        raise _unauthenticated()
    _require_staging_member(request, principal)
    request.state.principal = principal
    return principal


PrincipalDependency = Annotated[Principal, Depends(require_principal)]
