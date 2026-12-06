import json
from pathlib import Path

from typer.testing import CliRunner

from datareel.cli import app

FIXTURE_PATH = Path(__file__).parent / "fixtures"
runner = CliRunner()


def test_review_csv_and_apply_export_a_cleaned_dataset(tmp_path: Path) -> None:
    review_dir = tmp_path / "review"
    review_result = runner.invoke(
        app,
        [
            "review-csv",
            "--file",
            str(FIXTURE_PATH / "csv_import_review.csv"),
            "--output-dir",
            str(review_dir),
        ],
    )

    assert review_result.exit_code == 0, review_result.output
    review = json.loads((review_dir / "review.json").read_text(encoding="utf-8"))
    assert review["dataset"]["source"]["attributes"]["delimiter"] == ","
    assert any(item["type"] == "deduplicate" for item in review["transformations"])

    output_path = tmp_path / "cleaned" / "dataset.json"
    apply_result = runner.invoke(
        app,
        [
            "review-apply",
            "--review",
            str(review_dir / "review.json"),
            "--accept",
            "remove-duplicate-rows,normalize-mixed-probability-formats-column_2",
            "--reject",
            "acknowledge-outliers-column_3",
            "--output",
            str(output_path),
        ],
    )

    assert apply_result.exit_code == 0, apply_result.output
    cleaned = json.loads(output_path.read_text(encoding="utf-8"))
    assert cleaned["revision"] == 2
    assert len(cleaned["rows"]) == 4
    assert any(item["status"] == "applied" for item in cleaned["transformations"])


def test_review_table_accepts_delimited_text(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "review-table",
            "--text",
            "name;value\nalpha;1\nbeta;\n",
            "--output-dir",
            str(tmp_path / "review"),
        ],
    )

    assert result.exit_code == 0, result.output
    review = json.loads((tmp_path / "review" / "review.json").read_text("utf-8"))
    assert review["dataset"]["source"]["type"] == "pasted_table"
