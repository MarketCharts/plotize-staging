"""Asymmetric JWT verification and actual HTTP/ownership boundaries, offline."""

import asyncio
import json
from dataclasses import replace
from time import time
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi.testclient import TestClient
from starlette.requests import Request
from test_api_persistence import _project

from datareel.api.app import create_app
from datareel.api.auth import Principal, SupabaseJwtVerifier, get_principal
from datareel.api.config import load_api_settings
from datareel.api.errors import DataReelApiError
from datareel.api.ownership import OwnerScopedRepository
from datareel.api.persistence import SqliteFilesystemRepository

ISSUER = "https://fixture.supabase.co/auth/v1"
USER_A, USER_B = str(uuid4()), str(uuid4())


def settings(**changes):
    defaults = {"runtime_mode": "hosted", "auth_issuer": ISSUER,
                "auth_jwks_url": f"{ISSUER}/.well-known/jwks.json"}
    return replace(load_api_settings({}), **{**defaults, **changes})


def jwk(key, kid="one", algorithm="ES256"):
    adapter = jwt.algorithms.ECAlgorithm if algorithm == "ES256" else (
        jwt.algorithms.RSAAlgorithm
    )
    return {**json.loads(adapter.to_jwk(key.public_key())), "kid": kid,
            "alg": algorithm, "use": "sig"}


def token(key, *, kid="one", algorithm="ES256", **claims):
    payload = {"sub": USER_A, "iat": int(time()) - 1, "exp": int(time()) + 600,
               "iss": ISSUER, "aud": "authenticated", "role": "authenticated"}
    payload.update(claims)
    return jwt.encode(payload, key, algorithm=algorithm, headers={"kid": kid})


@pytest.fixture
def fixture():
    key = ec.generate_private_key(ec.SECP256R1())
    calls = []
    document = {"keys": [jwk(key)]}
    clock = [100.0]

    def serve(request):
        calls.append(request)
        assert str(request.url) == f"{ISSUER}/.well-known/jwks.json"
        return httpx.Response(200, json=document)

    verifier = SupabaseJwtVerifier(settings(), transport=httpx.MockTransport(serve),
                                   clock=lambda: clock[0])
    return key, verifier, document, calls, clock


def test_valid_jwt_and_cache_have_no_client_identity_authority(fixture):
    key, verifier, _, calls, _ = fixture
    assert verifier.verify(token(key, plan="pro", user_id=USER_B)) == Principal(USER_A)
    assert verifier.verify(token(key)) == Principal(USER_A)
    assert len(calls) == 1


def test_staging_rejects_signed_unapproved_account_with_forged_identity_claim(fixture):
    from types import SimpleNamespace

    key, verifier, *_ = fixture
    config = load_api_settings({
        "PLOTIZE_API_ENVIRONMENT": "staging", "PLOTIZE_RUNTIME_MODE": "hosted",
        "PLOTIZE_API_DOCS_ENABLED": "false", "PLOTIZE_STAGING_USER_IDS": USER_A,
        "PLOTIZE_AUTH_ISSUER": ISSUER,
        "PLOTIZE_AUTH_JWKS_URL": f"{ISSUER}/.well-known/jwks.json",
    })
    config.validate_hosted_auth()
    app = SimpleNamespace(state=SimpleNamespace(settings=config, jwt_verifier=verifier))

    def request(encoded):
        return Request({
            "type": "http", "app": app,
            "headers": [(b"authorization", f"Bearer {encoded}".encode())],
        })

    assert get_principal(request(token(key))) == Principal(USER_A)
    with pytest.raises(DataReelApiError) as failure:
        get_principal(request(token(key, sub=USER_B, user_id=USER_A)))
    assert failure.value.status == 403
    with pytest.raises(ValueError, match="Staging requires"):
        load_api_settings({"PLOTIZE_API_ENVIRONMENT": "staging"})


@pytest.mark.parametrize("changes", [
    {"exp": 1}, {"iat": int(time()) + 3600}, {"nbf": int(time()) + 3600},
    {"iss": "https://attacker.invalid/auth/v1"}, {"aud": "other"},
    {"sub": None}, {"sub": ""}, {"sub": "not-a-user"}, {"sub": 123},
    {"role": "service_role"}, {"is_anonymous": True},
])
def test_invalid_claims_are_401(fixture, changes):
    key, verifier, *_ = fixture
    with pytest.raises(DataReelApiError) as failure:
        verifier.verify(token(key, **changes))
    assert failure.value.status == 401


@pytest.mark.parametrize("missing", ["exp", "iat", "sub", "iss", "aud"])
def test_required_claims_cannot_be_absent(fixture, missing):
    key, verifier, *_ = fixture
    payload = jwt.decode(token(key), options={"verify_signature": False})
    del payload[missing]
    encoded = jwt.encode(payload, key, algorithm="ES256", headers={"kid": "one"})
    with pytest.raises(DataReelApiError):
        verifier.verify(encoded)


def test_forged_symmetric_unsigned_and_malformed_tokens_rejected(fixture):
    key, verifier, _, calls, _ = fixture
    forged = ec.generate_private_key(ec.SECP256R1())
    for value in [token(forged), token("x" * 32, algorithm="HS256"),
                  jwt.encode({"sub": USER_A}, "", algorithm="none"), "x.y.z",
                  "x" * 16_385]:
        with pytest.raises(DataReelApiError):
            verifier.verify(value)
    assert len(calls) <= 1
    assert verifier.verify(token(key)).user_id == USER_A


def test_rotation_cache_expiry_and_unknown_kid_backoff(fixture):
    key, verifier, document, calls, clock = fixture
    verifier.verify(token(key))
    rotated = ec.generate_private_key(ec.SECP256R1())
    document["keys"] = [jwk(key), jwk(rotated, "two")]
    clock[0] += 11
    assert verifier.verify(token(rotated, kid="two")).user_id == USER_A
    assert len(calls) == 2
    for i in range(10):
        with pytest.raises(DataReelApiError):
            verifier.verify(token(key, kid=f"missing-{i}"))
    assert len(calls) == 2
    clock[0] += 301
    document["keys"] = [jwk(rotated, "two")]
    with pytest.raises(DataReelApiError):
        verifier.verify(token(key))
    assert len(calls) == 3


def test_rs256_is_verified_without_algorithm_confusion():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    transport = httpx.MockTransport(lambda _: httpx.Response(
        200, json={"keys": [jwk(key, algorithm="RS256")]},
    ))
    verifier = SupabaseJwtVerifier(settings(), transport=transport)
    assert verifier.verify(token(key, algorithm="RS256")).user_id == USER_A


@pytest.mark.parametrize("body,status", [
    ({"keys": []}, 200), ({"keys": "invalid"}, 200), ({"keys": []}, 500),
    ({"keys": [{"kid": "one", "alg": "ES256"}]}, 200),
])
def test_jwks_errors_fail_closed(fixture, body, status):
    key, *_ = fixture
    verifier = SupabaseJwtVerifier(settings(), transport=httpx.MockTransport(
        lambda _: httpx.Response(status, json=body),
    ))
    with pytest.raises(DataReelApiError):
        verifier.verify(token(key))


def test_http_verification_cannot_bypass_actual_owner_scope(tmp_path, fixture):
    key, verifier, *_ = fixture
    store = SqliteFilesystemRepository(tmp_path)
    OwnerScopedRepository(store, Principal(USER_A)).create_project(_project())
    app = create_app(settings(), project_repository=store)
    app.state.jwt_verifier = verifier
    client = TestClient(app)
    path = "/v1/projects/project-1"
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"X-User-ID": USER_A}).status_code == 401
    assert client.get(path, headers={
        "Authorization": "Bearer forged",
    }).status_code == 401
    assert client.get(path, headers={
        "Authorization": f"Bearer {token(key)}",
    }).status_code == 200
    b = {"Authorization": f"Bearer {token(key, sub=USER_B)}", "X-User-ID": USER_A}
    assert client.get(path, headers=b).status_code == 404
    assert client.put(path + "/chart", headers=b, json={
        "expected_revision": 1, "chart_type": "bar",
    }).status_code == 404
    assert client.get("/v1/health").status_code == 200


@pytest.mark.parametrize("changes", [
    {"auth_issuer": ""}, {"auth_jwks_url": ""}, {"auth_audience": ""},
    {"auth_jwks_url": "https://evil.invalid/keys"},
    {"auth_issuer": "http://example.com/auth/v1"},
    {"auth_jwks_cache_seconds": 99999},
])
def test_hosted_startup_rejects_bad_configuration(changes):
    with pytest.raises(ValueError):
        create_app(settings(**changes))


def test_unauthenticated_upload_is_rejected_before_reading_body(tmp_path):
    app = create_app(
        settings(storage_root=tmp_path),
        project_repository=SqliteFilesystemRepository(tmp_path),
    )
    consumed = []

    async def exercise():
        async def content():
            consumed.append(True)
            yield b"untrusted upload"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver",
        ) as client:
            response = await client.post(
                "/v1/projects/csv", content=content(),
                headers={"Content-Type": "multipart/form-data; boundary=test"},
            )
            assert response.status_code == 401
            assert response.headers["cache-control"] == "private, no-store"

    asyncio.run(exercise())
    assert not consumed
