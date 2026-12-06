"""Frozen catalog of public contracts intended for future API consumers."""

from __future__ import annotations

from dataclasses import asdict, dataclass

CONTRACT_CATALOG_VERSION = "1.0"


@dataclass(frozen=True)
class PublicContract:
    """One stable top-level serialized contract and its owning boundary."""

    schema: str
    schema_version: str
    owner: str
    description: str


PUBLIC_CONTRACTS: tuple[PublicContract, ...] = (
    PublicContract(
        schema="datareel.dataset",
        schema_version="1.0",
        owner="datareel.dataset.Dataset",
        description="Immutable imported dataset revision.",
    ),
    PublicContract(
        schema="datareel.import-review",
        schema_version="1.0",
        owner="datareel.dataset_review.ImportReview",
        description="Explicit quality findings and transformation proposals.",
    ),
    PublicContract(
        schema="datareel.table-interpretation",
        schema_version="1.0",
        owner="datareel.table_interpretation.TableInterpretation",
        description="Deterministic parsed table profile and proposed interpretation.",
    ),
    PublicContract(
        schema="datareel.time-series",
        schema_version="1.0",
        owner="datareel.models.TimeSeries",
        description="Verified generic numeric time series.",
    ),
    PublicContract(
        schema="datareel.chart-spec",
        schema_version="1.0",
        owner="datareel.models.ChartSpec",
        description="Renderer-neutral selected chart definition.",
    ),
    PublicContract(
        schema="datareel.highlight-spec",
        schema_version="1.0",
        owner="datareel.project.HighlightSpec",
        description="Editable verified presentation highlight.",
    ),
    PublicContract(
        schema="datareel.research-highlight-spec",
        schema_version="1.0",
        owner="datareel.project.ResearchHighlightSpec",
        description="Independent selected external event with public citations.",
    ),
    PublicContract(
        schema="datareel.design-profile",
        schema_version="1.0",
        owner="datareel.project.DesignProfile",
        description="Constrained renderer-independent presentation settings.",
    ),
    PublicContract(
        schema="datareel.project",
        schema_version="1.0",
        owner="datareel.project.ProjectSpec",
        description="Reproducible local project aggregate.",
    ),
    PublicContract(
        schema="datareel.video-input",
        schema_version="1.0",
        owner="datareel.models.VideoInput / apps/renderer/src/video-input.ts",
        description="Cross-language validated renderer input adapter.",
    ),
)


def public_contract_catalog() -> dict[str, object]:
    """Return a JSON-ready immutable public-contract catalog."""
    return {
        "schema": "datareel.public-contract-catalog",
        "schema_version": CONTRACT_CATALOG_VERSION,
        "contracts": [asdict(contract) for contract in PUBLIC_CONTRACTS],
    }
