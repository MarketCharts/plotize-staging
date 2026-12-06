"""Local-only Supabase protocol fixture and real hosted API for auth smoke tests.

Never mount these fixture routes in a deployed application. No paid providers.
"""

import asyncio
import base64
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from datareel.api.app import create_app
from datareel.api.auth import Principal
from datareel.api.config import load_api_settings
from datareel.api.ownership import OwnerScopedRepository
from datareel.api.persistence import SqliteFilesystemRepository
from tests.test_api_persistence import _project

ISSUER = "http://127.0.0.1:8020/auth/v1"
ORIGIN = "http://localhost:3120"
KEY = ec.generate_private_key(ec.SECP256R1())
STORAGE = TemporaryDirectory(prefix="plotize-auth-smoke-")
settings = load_api_settings({
    "PLOTIZE_RUNTIME_MODE": "hosted", "PLOTIZE_AUTH_ISSUER": ISSUER,
    "PLOTIZE_AUTH_JWKS_URL": f"{ISSUER}/.well-known/jwks.json",
    "PLOTIZE_API_STORAGE_ROOT": STORAGE.name,
    "PLOTIZE_API_EXPENSIVE_REQUESTS_PER_MINUTE": "200",
    "PLOTIZE_DATABASE_URL": os.environ.get("PLOTIZE_AUTH_TEST_DATABASE_URL", ""),
    "PLOTIZE_HOSTED_RENDER_ENABLED": (
        "true" if os.environ.get('PLOTIZE_AUTH_TEST_DATABASE_URL') else "false"
    ),
})
store = (
    None if settings.database_url
    else SqliteFilesystemRepository(settings.storage_root)
)
app = create_app(settings, project_repository=store)
if not settings.database_url:
    @app.middleware("http")
    async def published_plan_fixture(request, call_next):
        if request.method != "GET" or request.url.path != "/v1/public/plans":
            return await call_next(request)
        if getattr(app.state, "public_catalog_unavailable", False):
            return JSONResponse({"code": "plan_catalog_unavailable"}, status_code=503)
        free = {
            "projects": 4, "storage": 100_000_000, "mp4": 2, "png": 100, "html": 10,
            "short_edge": 720, "long_edge": 1280, "duration": 30, "fps": 30,
            "watermark": True, "ai_title": 5, "ai_research": 0,
        }
        return JSONResponse({
            "plans": {"free": free, "pro": {
                **free, "projects": 24, "mp4": 20, "watermark": False, "ai_research": 8,
                "short_edge": 1080, "long_edge": 1920, "duration": 120, "fps": 60,
            }},
            "pro_monthly_cents": 2300,
            "checkout_enabled": True,
        })

    @app.put("/__test/public-catalog-unavailable")
    async def set_catalog_fixture(request: Request):
        app.state.public_catalog_unavailable = (await request.json())["value"] is True
        return {"ok": True}

if settings.database_url:
    from datareel.api.private_storage import SupabaseObjects

    class FixtureObjects:
        key = staticmethod(SupabaseObjects.key)

        def __init__(self):
            self.data = {}

        def put(self, key, path):
            self.data[key] = path.read_bytes()

        def read(self, key, maximum):
            assert len(self.data[key]) <= maximum
            yield self.data[key]

        def delete(self, key):
            self.data.pop(key, None)

    app.state.private_objects = FixtureObjects()
users: dict[str, dict] = {}
passwords: dict[str, str] = {}
refreshes: dict[str, str] = {}
links: dict[str, tuple[str, str]] = {}
codes: dict[str, tuple[str, str]] = {}
resources: dict[str, dict] = {}
outbox: list[dict] = []
refresh_count = 0


def user_for(email):
    return next((user for user in users.values() if user["email"] == email), None)


def create_user(email, password, *, confirmed=False, seed_project=True):
    uid = str(uuid4())
    created = datetime.now(UTC).isoformat()
    user = {"id": uid, "email": email, "aud": "authenticated",
            "role": "authenticated", "created_at": created,
            "email_confirmed_at": created if confirmed else None,
            "app_metadata": {"provider": "email"}, "user_metadata": {},
            "identities": []}
    users[uid] = user
    passwords[uid] = password
    if not seed_project:
        resources[uid] = {}
        return user
    repository = (
        app.state.postgres_store.for_principal(Principal(uid)) if store is None
        else OwnerScopedRepository(store, Principal(uid))
    )
    repository.create_project(
        _project().model_copy(update={"project_id": f"project-{uid}"}),
    )
    if store is None:
        resources[uid] = {}
        return user
    path = Path(STORAGE.name) / "fixture.html"
    path.write_text("<!doctype html><title>Private fixture</title>", encoding="utf-8")
    artifact = store.register_artifact(
        project_id=f"project-{uid}", project_revision=1, kind="html",
        content_type="text/html", source_path=path,
    )
    job, _ = store.create_or_get_export_job(
        project_id=f"project-{uid}", project_revision=1, export_format="png",
    )
    resources[uid] = {"artifact_id": artifact.artifact_id, "job_id": job.job_id}
    return user


def session(user, seconds=3600):
    now = int(time())
    token = jwt.encode({"sub": user["id"], "iss": ISSUER, "aud": "authenticated",
                        "iat": now, "exp": now + seconds, "role": "authenticated"},
                       KEY, algorithm="ES256", headers={"kid": "one"})
    refresh = str(uuid4())
    refreshes[refresh] = user["id"]
    return {"access_token": token, "refresh_token": refresh, "token_type": "bearer",
            "expires_in": seconds, "expires_at": now + seconds, "user": user}


def current_user(request):
    try:
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        claims = jwt.decode(token, KEY.public_key(), algorithms=["ES256"],
                            issuer=ISSUER, audience="authenticated")
        return users[claims["sub"]]
    except (jwt.PyJWTError, KeyError):
        raise HTTPException(401, "Invalid test session") from None


def mail(user, kind, destination=None):
    value = str(uuid4())
    links[value] = user["id"], kind
    next_page = destination or ("/reset-password" if kind == "recovery" else "/import")
    query = urlencode({"token_hash": value, "type": kind, "next": next_page})
    url = f"{ORIGIN}/auth/confirm?{query}"
    outbox.append({"email": user["email"], "url": url, "kind": kind})


@app.get("/auth/v1/.well-known/jwks.json")
def jwks():
    return {"keys": [{**json.loads(jwt.algorithms.ECAlgorithm.to_jwk(KEY.public_key())),
                      "alg": "ES256", "use": "sig", "kid": "one"}]}


@app.post("/auth/v1/signup")
async def signup(request: Request):
    data = await request.json()
    if user_for(data["email"]):
        raise HTTPException(422, "Existing user")
    user = create_user(
        data["email"], data["password"],
        seed_project=not data["email"].startswith("marketing-onboarding"),
    )
    if data["email"].startswith("pkce"):
        code = str(uuid4())
        codes[code] = user["id"], data["code_challenge"]
        outbox.append({"email": user["email"], "kind": "pkce",
                       "url": f"{ORIGIN}/auth/callback?code={code}&next=/account"})
    else:
        redirect = request.query_params.get("redirect_to", "")
        destination = parse_qs(urlsplit(redirect).query).get("next", [None])[0]
        mail(user, "email", destination)
    return user


@app.post("/auth/v1/token")
async def login(request: Request):
    global refresh_count
    data = await request.json()
    grant = request.query_params.get("grant_type")
    if grant == "refresh_token":
        uid = refreshes.pop(data.get("refresh_token"), None)
        if not uid:
            raise HTTPException(401, "Invalid refresh token")
        refresh_count += 1
        return session(users[uid])
    if grant == "pkce":
        pair = codes.pop(data.get("auth_code"), None)
        if not pair or not data.get("code_verifier"):
            raise HTTPException(401, "Invalid PKCE exchange")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(
            data["code_verifier"].encode(),
        ).digest()).decode().rstrip("=")
        if challenge != pair[1]:
            raise HTTPException(401, "Wrong verifier")
        users[pair[0]]["email_confirmed_at"] = datetime.now(UTC).isoformat()
        return session(users[pair[0]])
    if data.get("email", "").startswith("outage"):
        raise HTTPException(503, "Test auth outage")
    user = user_for(data.get("email"))
    if not user or passwords[user["id"]] != data.get("password"):
        raise HTTPException(401, "Invalid credentials")
    if not user["email_confirmed_at"]:
        raise HTTPException(401, "Email not verified")
    return session(user, seconds=2 if user["email"].startswith("refresh") else 3600)


@app.get("/auth/v1/user")
def get_user(request: Request):
    return current_user(request)


@app.put("/auth/v1/user")
async def update_user(request: Request):
    user = current_user(request)
    passwords[user["id"]] = (await request.json())["password"]
    return user


@app.post("/auth/v1/recover")
async def recover(request: Request):
    user = user_for((await request.json()).get("email"))
    if user:
        mail(user, "recovery")
    return {}


@app.post("/auth/v1/verify")
async def verify(request: Request):
    data = await request.json()
    pair = links.pop(data.get("token_hash"), None)
    if not pair or pair[1] != data.get("type"):
        raise HTTPException(401, "Invalid link")
    user = users[pair[0]]
    user["email_confirmed_at"] = datetime.now(UTC).isoformat()
    return session(user)


@app.post("/auth/v1/logout")
def logout(request: Request):
    user = current_user(request)
    for key in list(refreshes):
        if refreshes[key] == user["id"]:
            del refreshes[key]
    return {}


@app.get("/__test/state")
def state():
    return {"outbox": outbox, "refresh_count": refresh_count,
            "users": [{"id": u["id"], "email": u["email"]} for u in users.values()]}


@app.post("/__test/seed")
async def seed(request: Request):
    data = await request.json()
    user = create_user(data["email"], data["password"], confirmed=True)
    return {**session(user), "fixture": resources[user["id"]]}


@app.get("/v1/fixture/slow")
async def slow():
    await asyncio.sleep(4)
    return {"ok": True}


@app.post('/__test/render-next')
def render_next(request: Request):
    current_user(request)
    if not settings.database_url:
        raise HTTPException(503, 'PostgreSQL fixture required')
    from datareel.api.hosted_jobs import WorkerQueue
    from datareel.api.hosted_worker import HostedWorker
    queue = WorkerQueue(
        'postgresql://plotize_worker:phase6-worker-test-only'
        '@127.0.0.1:55432/plotize_phase4_test'
    )
    worker = HostedWorker(queue, app.state.private_objects, timeout=60)
    return {'worked': worker.run_next('preview')}
