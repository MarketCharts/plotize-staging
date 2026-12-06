"""Explicit, checksum-locked PostgreSQL migrations; never run at API startup."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import socket
from collections.abc import Callable
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg.conninfo import conninfo_to_dict

MIGRATION_DIRECTORY = Path(__file__).with_name("migrations")


def apply_migrations(
    admin_url: str,
    *,
    progress: Callable[[str], None] | None = None,
) -> list[int]:
    """Apply additive migrations atomically with administrator credentials."""
    applied = []
    report = progress or (lambda _: None)
    report("connection")
    with psycopg.connect(admin_url, connect_timeout=10) as connection:
        report("migration lock")
        connection.execute("SELECT pg_advisory_xact_lock(724681002)")
        report("migration metadata")
        connection.execute("CREATE SCHEMA IF NOT EXISTS plotize")
        connection.execute("""CREATE TABLE IF NOT EXISTS plotize.schema_migrations (
            version integer PRIMARY KEY, sha256 text NOT NULL,
            applied_at timestamptz NOT NULL DEFAULT now())""")
        for path in sorted(MIGRATION_DIRECTORY.glob("*.sql")):
            version = int(path.name.split("_", 1)[0])
            report(f"migration {version} checksum")
            content = path.read_text(encoding="utf-8")
            checksum = hashlib.sha256(content.encode()).hexdigest()
            existing = connection.execute(
                "SELECT sha256 FROM plotize.schema_migrations WHERE version = %s",
                (version,),
            ).fetchone()
            if existing:
                if existing[0] != checksum:
                    raise ValueError(f"Migration {version} checksum mismatch")
                continue
            report(f"migration {version} SQL")
            connection.execute(content, prepare=False)
            connection.execute(
                "INSERT INTO plotize.schema_migrations(version, sha256) VALUES (%s,%s)",
                (version, checksum),
            )
            applied.append(version)
        report("commit")
    return applied


def sanitized_failure(error: Exception, stage: str) -> str:
    """Classify diagnostics, never return provider text, identifiers or DSNs."""
    state = getattr(error, "sqlstate", None)
    state = (
        state
        if isinstance(state, str) and re.fullmatch(r"[0-9A-Z]{5}", state)
        else None
    )
    # libpq connection failures often have no SQLSTATE. Inspect internally only.
    message = str(error).lower()
    category, hint = "sql_error", "Inspect the migration and database logs privately."
    if isinstance(error, socket.gaierror):
        category, hint = (
            "dns",
            "Verify the Dashboard host and local DNS/network access.",
        )
    elif isinstance(error, TimeoutError):
        category, hint = (
            "timeout",
            "Check network/firewall access or a competing migration lock.",
        )
    elif isinstance(error, ConnectionRefusedError):
        category, hint = (
            "connection_refused",
            "Check the Dashboard port and database availability.",
        )
    elif isinstance(error, OSError) and not isinstance(error, psycopg.Error):
        category, hint = "file_error", "Check the readable environment/migration files."
    elif isinstance(error, ValueError) or (
        isinstance(error, psycopg.ProgrammingError) and stage == "configuration"
    ):
        category = (
            "checksum_mismatch" if "checksum mismatch" in message else "configuration"
        )
        hint = (
            "An applied migration changed. Restore its original file; "
            "do not reset the database."
            if category == "checksum_mismatch"
            else "Set a valid PostgreSQL migration connection string; "
            "URL-encode password characters."
        )
    elif state == "42501":
        category, hint = (
            "permissions",
            (
                "Use the approved migration/admin connection, not plotize_app. "
                "Check schema/database and role-creation permissions. "
                "No grants were changed here."
            ),
        )
    elif (
        state
        and state.startswith("28")
        or any(
            term in message
            for term in (
                "password authentication failed",
                "no password supplied",
                "sasl authentication",
                "tenant or user not found",
                "scram authentication",
            )
        )
    ):
        category, hint = (
            "authentication",
            (
                "Verify the database password and Dashboard connection username. "
                "Pooler usernames differ from direct usernames; "
                "API keys are not DB passwords."
            ),
        )
    elif any(
        term in message
        for term in (
            "could not translate host",
            "could not resolve",
            "name or service not known",
            "getaddrinfo",
            "nodename nor servname",
            "no such host",
        )
    ):
        category, hint = (
            "dns",
            "Verify the Dashboard host and local DNS/network access.",
        )
    elif "ssl" in message or "certificate" in message or "tls" in message:
        category, hint = (
            "ssl",
            (
                "Check sslmode=require or verify-full with the correct CA. "
                "Do not disable SSL."
            ),
        )
    elif state == "57014" or "timeout" in message or "timed out" in message:
        category, hint = (
            "timeout",
            "Check network/firewall access or a competing migration lock.",
        )
    elif "refused" in message or "10061" in message:
        category, hint = (
            "connection_refused",
            "Check the Dashboard port and database availability.",
        )
    elif any(
        term in message
        for term in (
            "network is unreachable",
            "no route to host",
            "10051",
            "10065",
            "cannot assign requested address",
        )
    ):
        category, hint = (
            "network",
            (
                "Check IPv4/IPv6 connectivity. Use the Dashboard session pooler "
                "if the direct endpoint is unreachable. Do not guess hosts."
            ),
        )
    elif state == "P0001" and "plotize_app must be an unprivileged" in message:
        category, hint = (
            "unsafe_application_role",
            (
                "An existing application role has elevated permissions or memberships. "
                "Ask the administrator to review it. "
                "The migration will not demote it automatically."
            ),
        )
    elif state in {"42P07", "42710"}:
        category, hint = (
            "schema_conflict",
            (
                "Existing objects conflict with migration history. Review and back up; "
                "do not drop tables or edit applied migration checksums."
            ),
        )
    elif isinstance(error, psycopg.OperationalError):
        category, hint = (
            "connection",
            "Check the Dashboard endpoint, network and database status.",
        )
    suffix = f"; SQLSTATE {state}" if state else ""
    return f"Migration failed [{category}] at {stage}{suffix}. {hint}"


def connection_check(
    admin_url: str,
    *,
    progress: Callable[[str], None],
    output: Callable[[str], None] | None = None,
) -> list[str]:
    """Read-only connectivity/privilege preflight; no DDL or role changes."""
    progress("configuration")
    config = conninfo_to_dict(admin_url)
    host = config.get("host", "")
    if not host or any(character in admin_url for character in "<>"):
        raise ValueError("Incomplete connection configuration")
    result = []

    def record(message: str) -> None:
        result.append(message)
        if output is not None:
            output(message)

    record("Connection string: parsed (value hidden).")
    record(
        "Fields: "
        + ", ".join(
            f"{key}={'present' if config.get(key) else 'not explicit'}"
            for key in ("host", "user", "password", "dbname")
        )
        + "."
    )
    is_pooler = host.endswith(".pooler.supabase.com")
    record(
        "Endpoint: Supabase session pooler."
        if is_pooler and config.get("port", "5432") == "5432"
        else "Endpoint: Supabase pooler; confirm session mode in Dashboard."
        if is_pooler
        else "Endpoint: direct or other PostgreSQL host."
    )
    progress("DNS")
    addresses = socket.getaddrinfo(
        host, int(config.get("port", "5432")), type=socket.SOCK_STREAM
    )
    families = {address[0] for address in addresses}
    record(
        f"DNS: IPv4={'yes' if socket.AF_INET in families else 'no'}, "
        f"IPv6={'yes' if socket.AF_INET6 in families else 'no'}."
    )
    progress("connection/authentication")
    # -c overrides session defaults only; the server enforces read-only statements.
    with psycopg.connect(
        admin_url, connect_timeout=10, options="-c default_transaction_read_only=on"
    ) as connection:
        progress("read-only permission checks")
        connection.execute("SET LOCAL statement_timeout = '5s'")
        role = connection.execute("""SELECT rolcreaterole, rolsuper,
            has_database_privilege(current_database(),'CREATE')
            FROM pg_roles WHERE rolname=current_user""").fetchone()
        encrypted = connection.execute(
            "SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()",
        ).fetchone()
        record(
            "Authentication: succeeded; "
            f"SSL={'yes' if encrypted and encrypted[0] else 'no'}."
        )
        record(
            f"Privileges: create_role={'yes' if role[0] or role[1] else 'no'}, "
            f"create_schema={'yes' if role[2] else 'no'}."
        )
        existing = connection.execute(
            "SELECT to_regnamespace('plotize') IS NOT NULL",
        ).fetchone()[0]
        record(f"Existing Plotize schema: {'yes' if existing else 'no'}.")
        if existing:
            permissions = connection.execute(
                "SELECT has_schema_privilege('plotize','USAGE'), "
                "has_schema_privilege('plotize','CREATE')",
            ).fetchone()
            record(
                f"Schema access: usage={'yes' if permissions[0] else 'no'}, "
                f"create={'yes' if permissions[1] else 'no'}."
            )
    record("Read-only check complete. No migrations or role changes executed.")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Read-only connection preflight"
    )
    parser.add_argument(
        "--env-file", type=Path, help="Explicit file; process variable wins"
    )
    arguments = parser.parse_args()
    stage = "configuration"

    def progress(value: str) -> None:
        nonlocal stage
        stage = value

    try:
        file_values = {}
        if arguments.env_file is not None:
            with arguments.env_file.open(encoding="utf-8") as stream:
                file_values = dotenv_values(stream=stream, interpolate=False)
        url = os.environ.get(
            "PLOTIZE_MIGRATION_DATABASE_URL",
            file_values.get("PLOTIZE_MIGRATION_DATABASE_URL") or "",
        )
        if not url:
            raise SystemExit(
                "Migration failed [configuration_missing]. Set "
                "PLOTIZE_MIGRATION_DATABASE_URL in this terminal, or use --env-file. "
                "The root .env is not loaded automatically."
            )
        conninfo_to_dict(url)
        if arguments.check:
            connection_check(
                url, progress=progress, output=lambda line: print(line, flush=True),
            )
        else:
            applied = apply_migrations(url, progress=progress)
            print(f"Applied migration versions: {applied}")
    except (psycopg.Error, ValueError, OSError) as error:
        raise SystemExit(sanitized_failure(error, stage)) from None


if __name__ == "__main__":
    main()
