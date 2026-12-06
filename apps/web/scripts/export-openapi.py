"""Write the FastAPI OpenAPI snapshot consumed by the generated web client."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from datareel.api.app import create_app
from datareel.api.billing import BillingConfig
from datareel.api.config import load_api_settings


def main() -> None:
    destination = Path(__file__).parents[1] / "openapi.json"
    document = create_app(
        settings=load_api_settings({}), billing_config=BillingConfig(),
    ).openapi()
    expected = json.dumps(document, indent=2, sort_keys=True) + "\n"
    if "--check" in sys.argv:
        if destination.read_text(encoding="utf-8") != expected:
            raise SystemExit("OpenAPI drift: regenerate apps/web/openapi.json")
    else:
        destination.write_text(expected, encoding="utf-8")


if __name__ == "__main__":
    main()
