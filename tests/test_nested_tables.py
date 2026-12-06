"""Nested transport quoting and real download regression, without network calls."""

import csv
import io
import json
from pathlib import Path

import pytest

from datareel.table_interpretation import interpret_table
from datareel.tabular import TableParseOptions, import_csv, parse_pasted_table

FIXTURE = Path(__file__).parent / "fixtures" / "bitcoin_historical_download.csv"


def wrap_rows(text):
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    for line in text.splitlines():
        writer.writerow([line])
    return output.getvalue()


def test_actual_download_and_nested_transport_are_equivalent(tmp_path):
    original = import_csv(FIXTURE)
    text = wrap_rows(FIXTURE.read_text(encoding="utf-8-sig"))
    path = tmp_path / "any filename.csv"
    path.write_text(text, encoding="utf-8-sig")
    decoded = import_csv(path)
    pasted = parse_pasted_table(text)
    assert len(decoded.rows) == len(original.rows) == 423
    for dataset in (decoded, pasted):
        assert dataset.columns == original.columns
        assert dataset.rows == original.rows
        assert any(f.id == "decoded-outer-csv-layer" for f in dataset.quality_findings)
        interpretation = interpret_table(dataset)
        assert interpretation.time.column == "Date"
        assert next(v.column for v in interpretation.values if v.selected) == "Price"


def test_supplied_example_thousands_volume_percent_and_full_column_dates():
    text = (
        'Date,"Price","Open","High","Low","Vol.","Change %"\n'
        '10/06/2025,"124,725.1","123,475.5","126,186.0","123,144.6",68.95K,1.01%\n'
        '10/13/2025,"125,000.0",124000,126000,123000,1.2M,N/A\n'
    )
    dataset = parse_pasted_table(wrap_rows(text))
    assert len(dataset.columns) == 7
    assert dataset.rows[0].values["column_1"].value == "2025-10-06T00:00:00Z"
    assert dataset.rows[0].values["column_2"].value == 124725.1
    assert dataset.rows[0].values["column_2"].raw == "124,725.1"
    assert dataset.rows[0].values["column_6"].value == 68950
    assert dataset.rows[0].values["column_7"].value == 1.01
    assert dataset.rows[1].values["column_7"].value is None


@pytest.mark.parametrize("delimiter", [",", ";", "\t", "|"])
def test_nested_delimiters_and_explicit_override(delimiter):
    text = delimiter.join(['Date', '"Value"']) + '\n'
    text += delimiter.join(['2026-01-01', '"1,234.5"']) + '\n'
    text += delimiter.join(['2026-01-02', '"2,345.6"'])
    for options in (None, TableParseOptions(delimiter=delimiter)):
        dataset = parse_pasted_table(wrap_rows(text), options=options)
        assert len(dataset.columns) == 2
        assert dataset.rows[0].values["column_2"].value == 1234.5


@pytest.mark.parametrize("text", [
    'Description\n"hello, world"\n"goodbye, world"',
    'Payload\n"Date,""Value"""\n"2026-01-01,2"',
])
def test_legitimate_single_column_is_not_unwrapped(text):
    dataset = parse_pasted_table(text)
    assert len(dataset.columns) == 1
    assert not any(f.id == "decoded-outer-csv-layer" for f in dataset.quality_findings)


def test_uneven_nested_rows_are_not_silently_decoded():
    dataset = parse_pasted_table(wrap_rows('Date,"Value"\n2026-01-01,2,3'))
    assert len(dataset.columns) == 1
    assert not any(f.id == "decoded-outer-csv-layer" for f in dataset.quality_findings)


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16"])
def test_nested_upload_review_and_project_creation(tmp_path, encoding):
    from test_api_import_reviews import _client

    client = _client(tmp_path)
    text = wrap_rows(
        'Date,"Price","Open"\n10/13/2025,"124,725.1",123000\n'
        '10/14/2025,"125,000.0",124000'
    )
    review = client.post('/v1/import-reviews/csv', files={
        'file': ('Bitcoin Historical Data.csv', text.encode(encoding), 'text/csv'),
    })
    assert review.status_code == 200, review.text
    pasted = client.post('/v1/import-reviews/table', json={'text': text})
    assert pasted.status_code == 200, pasted.text
    created = client.post('/v1/projects/csv', files={
        'file': ('Bitcoin Historical Data.csv', text.encode(encoding), 'text/csv'),
    }, data={'options': json.dumps({
        'title': 'Bitcoin', 'input_format': 'single', 'time_column': 'Date',
        'value_columns': ['Price'], 'unit': 'currency',
    })})
    assert created.status_code == 201, created.text


def test_ambiguous_dates_still_require_confirmation():
    text = wrap_rows('Date,"Price"\n10/06/2025,10\n10/07/2025,11')
    dataset = parse_pasted_table(text)
    assert dataset.rows[0].values['column_1'].value != '2025-10-06T00:00:00Z'
    resolved = parse_pasted_table(text, options=TableParseOptions(date_format='mdy'))
    assert resolved.rows[0].values['column_1'].value == '2025-10-06T00:00:00Z'
