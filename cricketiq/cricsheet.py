import json
from pathlib import Path

def batting_runs_by_player(match_path: Path) -> dict[str, int]:
    with match_path.open(encoding="UTF-8") as match_file:
        match = json.load(match_file)

    totals: dict[str, int] = {}

    for innings in match["innings"]:
        for over in innings["overs"]:
            for delivery in over["deliveries"]:
                batter = delivery["batter"]
                runs = delivery["runs"]["batter"]
                totals[batter] = totals.get(batter, 0) + runs

    return totals