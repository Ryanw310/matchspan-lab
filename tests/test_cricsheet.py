import json
from pathlib import Path

from cricketiq.cricsheet import batting_runs_by_player


def write_match(tmp_path: Path, innings: list[dict]) -> Path:
    match_path = tmp_path / "match.json"
    match_path.write_text(json.dumps({"innings": innings}), encoding="utf-8")
    return match_path


def test_excludes_extras_from_batter_total(tmp_path: Path) -> None:
    match_path = write_match(tmp_path, [{"overs": [{"deliveries": [
        {"batter": "Batter A", "runs": {"batter": 4, "extras": 0, "total": 4}},
        {"batter": "Batter A", "runs": {"batter": 0, "extras": 1, "total": 1}},
        {"batter": "Batter A", "runs": {"batter": 1, "extras": 1, "total": 2}},
        ]}]}])

    assert batting_runs_by_player(match_path) == {"Batter A": 5}


def test_sums_runs_across_overs_and_keeps_batters_seperate(tmp_path: Path) -> None:
    first_over = {"deliveries": [
        {"batter": "Batter A", "runs": {"batter": 2, "extras": 0, "total": 2}},
    ]}
    second_over = {"deliveries": [
        {"batter": "Batter A", "runs": {"batter": 4, "extras": 0, "total": 4}},
    ]}
    other_innings = {"overs": [{"deliveries": [
        {"batter": "Batter B", "runs": {"batter": 1, "extras": 0, "total": 1}},
    ]}]}
    match_path = write_match(tmp_path, [
        {"overs": [first_over, second_over]}, other_innings,
    ])

    assert batting_runs_by_player(match_path) == {"Batter A": 6, "Batter B": 1}


def test_keeps_zero_run_batter(tmp_path: Path) -> None:
    match_path = write_match(tmp_path, [{"overs": [{"deliveries": [
        {"batter": "Batter A", "runs": {"batter": 0, "extras": 0, "total": 0}},
    ]}]}])

    assert batting_runs_by_player(match_path) == {"Batter A": 0}