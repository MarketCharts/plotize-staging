"""Freeze tests for public serialized contracts."""

import json
from pathlib import Path

from datareel.contracts import public_contract_catalog
from datareel.dataset import Dataset
from datareel.dataset_review import ImportReview
from datareel.models import ChartSpec, TimeSeries, VideoInput
from datareel.project import (
    DesignProfile,
    HighlightSpec,
    ProjectSpec,
    ResearchHighlightSpec,
)
from datareel.table_interpretation import TableInterpretation

FIXTURE = Path(__file__).parent / "fixtures" / "contracts" / "public-contracts-v1.json"


def test_public_contract_catalog_matches_the_committed_v1_fixture() -> None:
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))

    assert public_contract_catalog() == expected


def test_public_contract_models_match_the_frozen_schema_versions() -> None:
    models = {
        "datareel.dataset": Dataset,
        "datareel.import-review": ImportReview,
        "datareel.table-interpretation": TableInterpretation,
        "datareel.time-series": TimeSeries,
        "datareel.chart-spec": ChartSpec,
        "datareel.highlight-spec": HighlightSpec,
        "datareel.research-highlight-spec": ResearchHighlightSpec,
        "datareel.design-profile": DesignProfile,
        "datareel.project": ProjectSpec,
        "datareel.video-input": VideoInput,
    }

    for contract in public_contract_catalog()["contracts"]:
        schema = contract["schema"]
        model = models[schema]
        assert model.model_fields["schema_"].default == schema
        assert (
            model.model_fields["schema_version"].default == contract["schema_version"]
        )
