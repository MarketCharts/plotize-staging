"""Bootstrap ONLY a disposable loopback test database; never a cloud database."""

import os
from urllib.parse import urlsplit

import psycopg

from datareel.api.migrate import apply_migrations


def main():
    url = os.environ["PLOTIZE_TEST_POSTGRES_ADMIN_URL"]
    parsed = urlsplit(url)
    if parsed.hostname not in {"localhost", "127.0.0.1"} or (
        parsed.path != "/plotize_phase4_test"
    ):
        raise SystemExit("Refusing to bootstrap a non-disposable database")
    apply_migrations(url)
    with psycopg.connect(url) as connection:
        connection.execute(
            "ALTER ROLE plotize_app LOGIN PASSWORD 'phase4-app-test-only'",
        )
        connection.execute(
            "ALTER ROLE plotize_worker LOGIN PASSWORD 'phase6-worker-test-only'"
        )
        connection.execute(
            "ALTER ROLE plotize_billing LOGIN PASSWORD 'phase8-billing-test-only'"
        )


if __name__ == "__main__":
    main()
