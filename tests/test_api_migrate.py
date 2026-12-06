"""Sanitized migration diagnostics and strictly read-only preflight contracts."""

import socket
import sys
from unittest.mock import MagicMock

import psycopg
import pytest

from datareel.api import migrate

SECRET = "private-password-and-source-data"
DSN = f"postgresql://private-user:{SECRET}@private-host.invalid/private-db"


@pytest.mark.parametrize(
    ("error", "category"),
    [
        (socket.gaierror("private-host.invalid"), "dns"),
        (
            psycopg.OperationalError("could not translate host private-host.invalid"),
            "dns",
        ),
        (psycopg.OperationalError("connection refused " + DSN), "connection_refused"),
        (psycopg.OperationalError("connection timeout expired " + DSN), "timeout"),
        (psycopg.OperationalError("network is unreachable " + DSN), "network"),
        (psycopg.OperationalError("SSL certificate verify failed " + DSN), "ssl"),
        (psycopg.OperationalError("Tenant or user not found " + DSN), "authentication"),
        (psycopg.errors.InvalidPassword(SECRET), "authentication"),
        (psycopg.errors.InsufficientPrivilege(SECRET), "permissions"),
        (psycopg.errors.SyntaxError(SECRET), "sql_error"),
        (psycopg.errors.DuplicateTable(SECRET), "schema_conflict"),
        (ValueError("Migration 1 checksum mismatch " + SECRET), "checksum_mismatch"),
        (
            psycopg.errors.RaiseException(
                "plotize_app must be an unprivileged " + SECRET
            ),
            "unsafe_application_role",
        ),
    ],
)
def test_failure_categories_never_echo_secrets(error, category):
    text = migrate.sanitized_failure(error, "migration 1 SQL")
    assert f"[{category}]" in text
    assert "migration 1 SQL" in text
    for private in (SECRET, DSN, "private-host", "private-user", "private-db"):
        assert private not in text


def test_missing_environment_does_not_connect_or_fall_back(monkeypatch):
    monkeypatch.delenv("PLOTIZE_MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.setenv("PLOTIZE_DATABASE_URL", DSN)
    monkeypatch.setattr(sys, "argv", ["migrate", "--check"])
    connect = MagicMock()
    monkeypatch.setattr(migrate.psycopg, "connect", connect)
    with pytest.raises(SystemExit, match="configuration_missing"):
        migrate.main()
    connect.assert_not_called()


def test_bad_dsn_reports_configuration_without_echo(monkeypatch):
    monkeypatch.setenv("PLOTIZE_MIGRATION_DATABASE_URL", f"https://{SECRET}")
    monkeypatch.setattr(sys, "argv", ["migrate", "--check"])
    with pytest.raises(SystemExit) as failure:
        migrate.main()
    assert "[configuration]" in str(failure.value)
    assert SECRET not in str(failure.value)


def test_explicit_env_file_and_process_precedence(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text(f"PLOTIZE_MIGRATION_DATABASE_URL={DSN}\n", encoding="utf-8")
    monkeypatch.delenv("PLOTIZE_MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.setattr(sys, "argv", ["migrate", "--check", "--env-file", str(path)])
    check = MagicMock(return_value=[])
    monkeypatch.setattr(migrate, "connection_check", check)
    migrate.main()
    assert check.call_args.args == (DSN,)
    other = "postgresql://fixture:other@localhost/test"
    monkeypatch.setenv("PLOTIZE_MIGRATION_DATABASE_URL", other)
    migrate.main()
    assert check.call_args.args == (other,)


def test_preflight_uses_read_only_transaction_and_no_ddl(monkeypatch):
    monkeypatch.setattr(
        migrate.socket,
        "getaddrinfo",
        lambda *a, **k: [
            (socket.AF_INET6, socket.SOCK_STREAM, 0, "", ("::1", 5432)),
        ],
    )
    connect = MagicMock()
    connection = connect.return_value.__enter__.return_value
    connection.execute.return_value.fetchone.side_effect = [
        (True, False, True),
        (True,),
        (True,),
        (True, True),
    ]
    monkeypatch.setattr(migrate.psycopg, "connect", connect)
    progress = []
    report = migrate.connection_check(DSN, progress=progress.append)
    assert "default_transaction_read_only=on" in connect.call_args.kwargs["options"]
    assert connect.call_args.kwargs["connect_timeout"] == 10
    statements = [call.args[0].strip() for call in connection.execute.call_args_list]
    assert all(
        sql.startswith(("SELECT", "SET LOCAL statement_timeout")) for sql in statements
    )
    assert "IPv4=no, IPv6=yes" in " ".join(report)
    assert SECRET not in " ".join(report)
    assert "read-only permission checks" in progress


def test_main_reports_exact_failure_stage_without_sql_text(monkeypatch):
    monkeypatch.setenv("PLOTIZE_MIGRATION_DATABASE_URL", DSN)
    monkeypatch.setattr(sys, "argv", ["migrate"])

    def fail(url, *, progress):
        progress("migration 1 SQL")
        raise psycopg.errors.InsufficientPrivilege(SECRET)

    monkeypatch.setattr(migrate, "apply_migrations", fail)
    with pytest.raises(SystemExit) as failure:
        migrate.main()
    assert "[permissions] at migration 1 SQL; SQLSTATE 42501" in str(failure.value)
    assert SECRET not in str(failure.value)
