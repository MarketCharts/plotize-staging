"""Operator CLI for the bounded Stripe reconciliation worker."""

import argparse
import json
import os
import signal
import threading
import time
from uuid import UUID

import psycopg

from .billing import BillingConfig, BillingWorker, stripe_client


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "reconcile", "failed"))
    parser.add_argument("--env-file")
    parser.add_argument("--owner", type=UUID)
    parser.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()
    if not 1 <= args.limit <= 100 or (args.owner and args.command != "reconcile"):
        parser.error("Use --limit 1..100 and --owner only with reconcile")
    if args.env_file:
        from dotenv import load_dotenv

        load_dotenv(args.env_file, override=False)
    try:
        config = BillingConfig.from_env()
        config.validate(
            os.environ.get("PLOTIZE_RUNTIME_MODE", "local"),
            os.environ.get("PLOTIZE_API_ENVIRONMENT", "development"),
            worker=True,
        )
        if not config.enabled:
            raise ValueError("Billing is disabled")
        worker = BillingWorker(
            os.environ["PLOTIZE_BILLING_DATABASE_URL"],
            config,
            stripe_client(config),
        )
        if args.command == "failed":
            with worker.connect() as connection:
                for row in connection.execute(
                    "SELECT * FROM plotize.billing_failures(%s,%s)",
                    (config.mode, args.limit),
                ):
                    print(*row)
        elif args.command == "reconcile":
            processed = failures = 0
            for _ in range(1 if args.owner else args.limit):
                result = worker.run_one(args.owner)
                if result is None:
                    break
                processed += int(result)
                failures += int(not result)
            print(f"Reconciled: {processed}; failed: {failures}")
            if failures:
                raise SystemExit(1)
        else:
            shutdown = threading.Event()
            signal.signal(signal.SIGTERM, lambda *_: shutdown.set())
            signal.signal(signal.SIGINT, lambda *_: shutdown.set())
            heartbeat = 0.0
            while not shutdown.is_set():
                try:
                    result = worker.run_one()
                    if result is not None:
                        print(json.dumps({
                            "event": "billing_reconciled", "success": result,
                        }), flush=True)
                    if time.monotonic() >= heartbeat:
                        print('{"event":"billing_worker_heartbeat"}', flush=True)
                        heartbeat = time.monotonic() + 60
                    if result is not True:
                        shutdown.wait(2)
                except psycopg.Error:
                    print("Billing database operation failed; retrying.", flush=True)
                    shutdown.wait(5)
    except (ValueError, KeyError, OSError, psycopg.Error):
        raise SystemExit(
            "Billing configuration or database operation failed."
        ) from None
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
