from datareel.dataset_inference import (
    apply_inference_override,
    infer_dataset_columns,
)
from datareel.tabular import parse_pasted_table


def test_infers_ranked_roles_and_units_for_a_clear_dataset() -> None:
    dataset = parse_pasted_table(
        "observed_at,region,customer_id,customer_name,probability,conversion_percent,"
        "revenue,registrations,duration_seconds\n"
        "2026-07-09T12:00:00Z,North,c-1,Ada,0.2,20,100.5,12,30\n"
        "2026-07-09T12:10:00Z,South,c-2,Bea,0.5,50,120.0,18,45\n"
        "2026-07-09T12:20:00Z,North,c-3,Cy,0.8,80,140.0,25,60\n"
    )

    inference = infer_dataset_columns(dataset)
    by_name = {
        column.name: next(
            item for item in inference.columns if item.column_id == column.id
        )
        for column in dataset.columns
    }

    assert by_name["observed_at"].role_suggestions[0].role == "time"
    assert by_name["region"].role_suggestions[0].role == "category"
    assert by_name["customer_id"].role_suggestions[0].role == "identifier"
    assert by_name["customer_name"].role_suggestions[0].role == "label"
    assert by_name["probability"].unit_suggestions[0].unit == "probability"
    assert by_name["conversion_percent"].unit_suggestions[0].unit == "percent"
    assert by_name["revenue"].unit_suggestions[0].unit == "currency"
    assert by_name["registrations"].unit_suggestions[0].unit == "count"
    assert by_name["duration_seconds"].unit_suggestions[0].unit == "duration"
    assert by_name["revenue"].unit_suggestions[-1].unit == "number"
    assert all(
        suggestion.reasons
        for item in inference.columns
        for suggestion in item.role_suggestions
    )


def test_keeps_ambiguous_numeric_data_as_ranked_suggestions() -> None:
    dataset = parse_pasted_table("value,unused\n0.2,a\n0.5,b\n0.8,c\n")
    before = dataset.model_dump(mode="json", by_alias=True)

    inference = infer_dataset_columns(dataset)
    suggestions = inference.columns[0].unit_suggestions

    assert [suggestion.unit for suggestion in suggestions] == ["probability", "number"]
    assert suggestions[0].confidence < 0.8
    assert dataset.model_dump(mode="json", by_alias=True) == before


def test_explicit_override_returns_a_new_visible_interpretation() -> None:
    dataset = parse_pasted_table("value,unused\n0.2,a\n0.5,b\n0.8,c\n")
    inference = infer_dataset_columns(dataset)

    overridden = apply_inference_override(
        inference,
        column_id=dataset.columns[0].id,
        role="measure",
        unit="percent",
    )

    assert overridden.columns[0].role_suggestions[0].role == "measure"
    assert overridden.columns[0].role_suggestions[0].confidence == 1.0
    assert overridden.columns[0].unit_suggestions[0].unit == "percent"
    assert (
        inference.columns[0].role_suggestions != overridden.columns[0].role_suggestions
    )
