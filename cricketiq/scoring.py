import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

RULE_FILE =(
    Path(__file__).resolve().parents[1]
    / "config" / "scoring" / "bbl16-2026-27.json"
)

def load_rules(path: Path = RULE_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))

@dataclass(frozen=True)
class MatchStats:
    runs: int | None = 0
    balls_faced: int | None = 0
    wickets: int | None = 0
    legal_balls: int | None = 0
    runs_conceded: int | None = 0
    balls_per_over: int | None = 6
    maidens: int | None = 0
    dots: int | None = 0
    extra_events: int | None = 0
    catches: int | None = 0
    run_outs: int | None = 0
    stumpings: int | None = 0
    scope_warning: str | None = None


@dataclass(frozen=True)
class Component:
    rule_code: str
    event_count: int | None
    points: int | None
    explanation: str


@dataclass(frozen=True)
class Score:
    completeness: str
    total_points: int | None
    components: list[Component]

    @property
    def known_subtotal(self) -> int:
        return sum(c.points for c in self.components if c.points is not None)


def linear(code, count, multiplier, label):
    if count is None:
        return Component(code, None, None, f"{label}: Input or attribution unresolved.")
    return Component(code, count, count * multiplier, f"{count} x {multiplier}({label})")


def batting_milestone(runs, rules):
    if runs is None:
        return Component("BAT-02", None, None, "Batting runs unavailable")
    if runs >= 100:
        return Component("BAT-02", runs, None, "100-run milestone stacking awaits clarification.")
    points = rules["fifty_points"] if runs >= 50 else 0
    return Component("BAT-02", runs, points, f"Run milestone: {runs} runs.")


def strike_rate(stats, rules):
    if stats.runs is not None and stats.runs < rules["minimum_strike_rate_runs"]:
        return Component("BAT-03", stats.runs, 0, "minimum batting runs not reached.")
    if stats.runs is None or stats.balls_faced is None or stats.balls_faced <= 0:
        return Component("BAT-03", None, None, "Balls faced or batting runs unavailable.")
    rate = Fraction(100 * stats.runs, stats.balls_faced)
    points = next((p for threshold, p in rules["strike_rate_bands"] if rate >= threshold), 0)

    #If rounding to two decimal points could cross a band boundary, withold it.
    if any(rate < t and t - rate <= Fraction(1, 100) for t, _ in rules["strike_rate_bands"]):
        return Component("BAT-03", stats.balls_faced, None, "Strike-rate rounding boundary unresolved.")
    return Component("BAT=03", stats.balls_faced, points, f"Strike rate: {float(rate):.2f}.")


def economy(stats, rules):
    if stats.legal_balls == 0:
        return Component("BWL-06", 0, 0, "No legal balls bowled.")

    if stats.legal_balls is None or stats.balls_per_over is None or stats.balls_per_over <= 0:
        return Component("BWL-06", None, None, "Legal balls or over length unavailable.")

    minimum = rules["minimum_economy_overs"] * stats.balls_per_over

    if stats.legal_balls < minimum:
        return Component("BWL-06", stats.legal_balls, 0, "Minimum overs not reached.")

    if stats.runs_conceded is None:
        return Component("BWL-06", stats.legal_balls, None, "Bowler runs conceded unavailable.")

    rate = Fraction(
        stats.runs_conceded * stats.balls_per_over,
        stats.legal_balls
    )

    if any(t < rate and rate - t <= Fraction(1, 100) for t, _ in rules["economy_bands"]):
        return Component("BWL-06", stats.legal_balls, None, "Economy rounding boundary unresolved.")

    points = next(
        (p for threshold, p in rules["economy_bands"] if rate <= threshold),
        0
    )

    return Component("BWL-06", stats.legal_balls, points, f"Economy: {float(rate):.2f}.")


def calculate_score(stats: MatchStats, rules: dict) -> Score:
    batting, bowling, fielding = rules["batting"], rules["bowling"], rules["fielding"]
    groups = None if stats.wickets is None else stats.wickets // 3
    components = [
        linear("BAT-01", stats.runs, batting["run_points"], "batter runs"),
        batting_milestone(stats.runs, batting),
        strike_rate(stats, batting),
        linear("BWL-01", stats.wickets, bowling["wicket_points"], "bowler wickets"),
        linear("BWL-02", groups, bowling["three_wicket_points"], "three-wicket groups"),
        linear("BWL-03", stats.maidens, bowling["maiden_points"], "maidens"),
        linear("BWL-04", stats.dots, bowling["dot_points"], "dot deliveries"),
        linear("BWL-05", stats.extra_events, bowling["extra_points"], "wide/no-ball deductions"),
        economy(stats, bowling),
        linear("FLD-01", stats.catches, fielding["catch_points"], "catches"),
        linear("FLD-02", stats.run_outs, fielding["run_out_points"], "credited run-outs"),
        linear("FLD-03", stats.stumpings, fielding["stumping_points"], "stumpings"),
    ]
    if stats.scope_warning:
        components.append(Component("GEN-01", None, None, stats.scope_warning))
    if any(c.points is None for c in components):
        return Score("partial", None, components)
    return Score("complete", sum(c.points for c in components), components)
