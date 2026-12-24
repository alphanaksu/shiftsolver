"""Tests for shiftsolver/compare.py. The rules come from docs/SPEC.md, section 8 item 5."""

import pytest

from shiftsolver.baseline import build_baseline
from shiftsolver.compare import Comparison, Summary, compare
from shiftsolver.loader import load
from shiftsolver.model import solve
from test_datasets import DATA_FOLDER
from test_model import DAY, MON, SETTINGS, available, need_at, person


# --- When the wage saving is shown ---


def saving(baseline, solver):
    """Return the wage saving for two rosters.

    Each roster is (wages, missing staff, without supervisor, below minimum).
    """
    return Comparison(Summary(*baseline), Summary(*solver)).wage_saving_percent


@pytest.mark.parametrize(
    "baseline, solver, percent",
    [
        ((1000, 0, 0, 0), (900, 0, 0, 0), 10),  # cheaper, no shortfall at all
        ((1000, 5, 4, 3), (900, 5, 4, 3), 10),  # cheaper, equal shortfalls
        ((1000, 5, 4, 3), (900, 4, 3, 2), 10),  # cheaper, fewer shortfalls
        ((1000, 5, 4, 3), (900, 0, 4, 3), 10),  # cheaper, one kind is lower
        ((1000, 0, 0, 0), (999, 0, 0, 0), 0.1),  # one cent is enough
        ((800, 0, 0, 0), (600, 0, 0, 0), 25),  # percent of the baseline's wages
        ((1000, 9, 0, 0), (0, 9, 0, 0), 100),  # the solver pays nothing
    ],
)
def test_saving_is_shown(baseline, solver, percent):
    assert saving(baseline, solver) == pytest.approx(percent)


@pytest.mark.parametrize(
    "baseline, solver",
    [
        ((1000, 5, 4, 3), (900, 6, 4, 3)),  # cheaper, but more missing staff
        ((1000, 5, 4, 3), (900, 5, 5, 3)),  # cheaper, but more hours without a supervisor
        ((1000, 5, 4, 3), (900, 5, 4, 4)),  # cheaper, but more hours below the minimum
        ((1000, 9, 9, 9), (900, 0, 0, 10)),  # fewer gaps in total do not make up for it
        ((1000, 0, 0, 0), (1100, 0, 0, 0)),  # more expensive
        ((1000, 9, 9, 9), (1100, 0, 0, 0)),  # more expensive, even with fewer gaps
        ((1000, 0, 0, 0), (1000, 0, 0, 0)),  # equal wages
        ((1000, 9, 9, 9), (1000, 0, 0, 0)),  # equal wages, even with fewer gaps
        ((0, 9, 0, 0), (0, 9, 0, 0)),  # both pay nothing: no division by zero
        ((0, 9, 0, 0), (1000, 0, 0, 0)),  # baseline pays nothing
    ],
)
def test_saving_is_not_shown(baseline, solver):
    assert saving(baseline, solver) is None


# --- What is counted for each roster ---


def small_week(**settings):
    """One worker who is no supervisor, and a Monday that needs three people for 8 hours."""
    return {
        "staff": [person("A01", wage_cents=1000, min_hours=20, is_supervisor=0)],
        "availability": available("A01", days=[MON]),
        "shifts": [DAY],
        "settings": SETTINGS | settings,
        "need": need_at(*[(MON, hour) for hour in range(8, 16)], people=3),
    }


def test_each_number_is_counted_separately():
    inputs = small_week()
    comparison = compare(build_baseline(**inputs), solve(**inputs), **inputs)
    # One 8-hour shift: two people missing for 8 hours, and 12 of the 20 contract hours.
    expected = Summary(
        wage_cents=8000,
        missing_staff_hours=16,
        hours_without_supervisor=8,
        hours_below_minimum=12,
    )
    assert comparison == Comparison(baseline=expected, solver=expected)


def test_shortfalls_are_counted_even_if_the_penalties_are_zero():
    inputs = small_week(penalty_short_cents=0, penalty_sup_cents=0, penalty_min_hours_cents=0)
    comparison = compare(build_baseline(**inputs), solve(**inputs), **inputs)
    # Without penalties an empty roster is the cheapest one. That is not a saving.
    assert comparison.solver == Summary(0, 24, 8, 20)
    assert comparison.baseline == Summary(8000, 16, 8, 12)
    assert comparison.wage_saving_percent is None


@pytest.mark.parametrize("broken_name", ["baseline", "solver"])
def test_a_roster_that_breaks_a_hard_rule_is_an_error(broken_name):
    inputs = small_week()
    results = {"baseline": build_baseline(**inputs), "solver": solve(**inputs)}
    results[broken_name].roster *= 2  # the same row twice fails V0
    with pytest.raises(ValueError, match=rf"the {broken_name} roster .*\(V0\)"):
        compare(results["baseline"], results["solver"], **inputs)


# --- Sample datasets (SPEC section 10) ---


@pytest.mark.parametrize(
    "dataset, baseline, solver, percent",
    [
        ("cafe_small", (3677, 13, 0, 0), (3668, 0, 0, 0), 0.2),
        ("callcenter", (23680, 0, 0, 0), (23272, 0, 0, 0), 1.7),
        ("cafe_stress", (2959, 81, 24, 0), (3330, 44, 16, 0), None),
    ],
)
def test_datasets(dataset, baseline, solver, percent):
    inputs, _ = load(DATA_FOLDER / dataset)
    solution = solve(**inputs)
    if solution.status != "OPTIMAL":
        pytest.skip("the time limit was reached, so the numbers may differ")

    comparison = compare(build_baseline(**inputs), solution, **inputs)
    assert in_euros(comparison.baseline) == baseline
    assert in_euros(comparison.solver) == solver
    if percent is None:
        assert comparison.wage_saving_percent is None
    else:
        assert round(comparison.wage_saving_percent, 1) == percent


def in_euros(summary):
    """Return (wages in whole euros, then the three shortfalls)."""
    return (round(summary.wage_cents / 100), *summary.shortfalls)
