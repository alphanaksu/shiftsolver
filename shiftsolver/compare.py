"""Put the solver's roster next to the baseline's (docs/SPEC.md, section 8 item 5).

Wages and shortfalls stay separate numbers. There is no total with penalties, because
penalties are points that show priority, not real money.
"""

from dataclasses import dataclass

from shiftsolver.validate import validate


@dataclass
class Summary:
    """What one roster costs, and the three kinds of shortfall in it."""

    wage_cents: int
    missing_staff_hours: int  # C1
    hours_without_supervisor: int  # C2
    hours_below_minimum: int  # C6

    @property
    def shortfalls(self):
        return (
            self.missing_staff_hours,
            self.hours_without_supervisor,
            self.hours_below_minimum,
        )


@dataclass
class Comparison:
    """The result of compare()."""

    baseline: Summary
    solver: Summary

    @property
    def wage_saving_percent(self):
        """How much lower the solver's wages are, in percent (not rounded).

        None means there is no saving to show: the solver is not cheaper, or it has more of
        some shortfall. In that case "cheaper" could simply mean "left more gaps".
        """
        saved_cents = self.baseline.wage_cents - self.solver.wage_cents
        has_more_gaps = any(
            solver > baseline
            for solver, baseline in zip(self.solver.shortfalls, self.baseline.shortfalls)
        )
        if saved_cents <= 0 or has_more_gaps:
            return None
        # Baseline wages of 0 never get here, because no wages are lower than 0.
        return 100 * saved_cents / self.baseline.wage_cents


def compare(baseline, solution, staff, availability, shifts, settings, need):
    """Compare two finished rosters for the same week and return a Comparison.

    baseline and solution are the results of build_baseline() and solve(). The other inputs
    are the same ones that were given to both of them.
    """
    inputs = (staff, availability, shifts, settings, need)
    return Comparison(
        baseline=_summarize("baseline", baseline, inputs),
        solver=_summarize("solver", solution, inputs),
    )


def _summarize(name, result, inputs):
    """Let the referee count the shortfalls, so both rosters are measured the same way."""
    report = validate(result.roster, *inputs)
    if not report.passed:
        broken = ", ".join(rule for rule, found in report.violations.items() if found)
        raise ValueError(f"the {name} roster cannot be compared, it breaks hard rules ({broken})")
    return Summary(
        wage_cents=result.wage_cents,
        missing_staff_hours=sum(report.short.values()),
        hours_without_supervisor=len(report.supshort),
        hours_below_minimum=sum(report.minshort.values()),
    )
