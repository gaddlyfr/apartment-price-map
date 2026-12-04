from __future__ import annotations

from typer.testing import CliRunner

from apartment_price_map.cli import app

runner = CliRunner()


def test_help_lists_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in ("sample", "districts", "scrape", "process", "map", "dashboard", "run-all"):
        assert command in result.output
