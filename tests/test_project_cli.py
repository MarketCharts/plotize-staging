from pathlib import Path

from typer.testing import CliRunner

from datareel.cli import app
from datareel.project import load_project

FIXTURES = Path(__file__).parent / "fixtures"
runner = CliRunner()


def test_project_cli_create_recommend_inspect_and_set_chart(tmp_path: Path) -> None:
    project_file = tmp_path / "project.json"
    create = runner.invoke(
        app,
        [
            "project",
            "create",
            "--source",
            "csv",
            "--file",
            str(FIXTURES / "csv_multi_wide.csv"),
            "--format",
            "wide",
            "--time-column",
            "timestamp",
            "--value-columns",
            "OpenAI,Anthropic,Google",
            "--unit",
            "percent",
            "--output",
            str(project_file),
        ],
    )
    recommend = runner.invoke(app, ["project", "recommend", str(project_file)])
    select = runner.invoke(
        app,
        [
            "project",
            "chart",
            "set",
            str(project_file),
            "--chart-type",
            "line",
        ],
    )
    inspect = runner.invoke(app, ["project", "inspect", str(project_file)])

    assert create.exit_code == 0, create.output
    assert recommend.exit_code == 0, recommend.output
    assert select.exit_code == 0, select.output
    assert inspect.exit_code == 0, inspect.output
    project = load_project(project_file)
    assert project.chart_spec is not None
    assert project.chart_spec.chart_type == "line"
    assert "Series: 3" in inspect.output
    assert "revision 1" in inspect.output
    assert "timestamp (datetime)" in inspect.output
    assert "Open quality findings:" in inspect.output


def test_project_cli_runs_saved_csv_project_through_html_and_png_export(
    tmp_path: Path,
) -> None:
    project_file = tmp_path / "project.json"
    commands = [
        [
            "project", "create", "--source", "csv", "--file",
            str(FIXTURES / "csv_multi_wide.csv"), "--format", "wide",
            "--time-column", "timestamp", "--value-columns",
            "OpenAI,Anthropic,Google", "--unit", "percent", "--output",
            str(project_file),
        ],
        ["project", "recommend", str(project_file)],
        ["project", "chart", "set", str(project_file), "--chart-type", "line"],
        [
            "project", "highlights", "select", str(project_file),
            "--rank", "1", "--highlight-id", "primary",
        ],
        [
            "project", "text", "generate", str(project_file), "--mode", "story",
            "--ai-context", "AI model market shares",
        ],
        ["project", "design", "set", str(project_file), "--profile", "dark"],
    ]
    for command in commands:
        result = runner.invoke(app, command)
        assert result.exit_code == 0, result.output

    first_html = tmp_path / "first.html"
    second_html = tmp_path / "second.html"
    png = tmp_path / "chart.png"
    for export_format, output in (
        ("html", first_html),
        ("html", second_html),
        ("png", png),
    ):
        result = runner.invoke(
            app,
            [
                "export", str(project_file), "--format", export_format,
                "--output", str(output),
            ],
        )
        assert result.exit_code == 0, result.output

    project = load_project(project_file)
    assert project.generated_text[-1].generation_mode == "story"
    assert project.ai_context == "AI model market shares"
    assert project.primary_highlight_id == "primary"
    assert project.design_profile.name == "dark"
    assert first_html.read_bytes() == second_html.read_bytes()
    assert png.read_bytes().startswith(b"\x89PNG")


def test_project_cli_polymarket_source_does_not_require_csv_columns(
    tmp_path: Path, monkeypatch
) -> None:
    project_file = tmp_path / "polymarket.json"
    template = load_project(
        _create_project_fixture(tmp_path / "template.json")
    )

    async def fake_create(**kwargs):
        assert kwargs["markets"] == "all"
        assert kwargs["outcome"] == "yes"
        return template

    monkeypatch.setattr(
        "datareel.project_cli.create_polymarket_project", fake_create
    )
    result = runner.invoke(
        app,
        [
            "project", "create", "--source", "polymarket", "--url",
            "https://polymarket.com/event/example", "--start",
            "2026-07-01T00:00:00Z", "--end", "2026-07-02T00:00:00Z",
            "--output", str(project_file),
        ],
    )

    assert result.exit_code == 0, result.output
    assert project_file.is_file()


def _create_project_fixture(path: Path) -> Path:
    result = runner.invoke(
        app,
        [
            "project", "create", "--source", "csv", "--file",
            str(FIXTURES / "csv_multi_wide.csv"), "--format", "wide",
            "--time-column", "timestamp", "--value-columns",
            "OpenAI,Anthropic,Google", "--unit", "percent", "--output",
            str(path),
        ],
    )
    assert result.exit_code == 0, result.output
    return path
