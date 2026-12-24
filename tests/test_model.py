"""Tests for shiftsolver/model.py. The rules come from docs/SPEC.md, sections 6 to 8."""

import pytest

from shiftsolver.model import solve
from shiftsolver.requirements import staff_requirements
from shiftsolver.validate import validate
from test_datasets import DATASETS, read_rows, read_settings

MON, TUE, WED, THU, FRI, SAT, SUN = range(7)

SETTINGS = {
    "min_rest_hours": 11,
    "min_days_off": 2,
    "penalty_short_cents": 100_000,
    "penalty_sup_cents": 30_000,
    "penalty_min_hours_cents": 20_000,
    "time_limit_sec": 10,
}

EARLY = {"shift_id": "EARLY", "start_hour": 0, "length_hours": 4}
DAY = {"shift_id": "DAY", "start_hour": 8, "length_hours": 8}
LATE_DAY = {"shift_id": "LATE_DAY", "start_hour": 9, "length_hours": 8}
EVENING = {"shift_id": "EVENING", "start_hour": 14, "length_hours": 8}
AFTERNOON = {"shift_id": "AFTERNOON", "start_hour": 16, "length_hours": 4}
NIGHT = {"shift_id": "NIGHT", "start_hour": 22, "length_hours": 8}


def person(employee_id="S01", wage_cents=1500, min_hours=0, max_hours=40, is_supervisor=1):
    return {
        "employee_id": employee_id,
        "wage_cents": wage_cents,
        "min_hours": min_hours,
        "max_hours": max_hours,
        "is_supervisor": is_supervisor,
    }


def available(employee_id="S01", days=range(7), earliest_start=0, latest_end=48):
    return [
        {
            "employee_id": employee_id,
            "day": day,
            "earliest_start": earliest_start,
            "latest_end": latest_end,
        }
        for day in days
    ]


def need_at(*day_hours, people=1):
    """Return 168 hourly needs: the given number of people at each (day, hour), else 0."""
    slots = {24 * day + hour for day, hour in day_hours}
    return [people if slot in slots else 0 for slot in range(168)]


def solve_and_check(staff, availability, shifts, need, settings=SETTINGS):
    """Solve, let the referee check the roster, and return the solution and the report.

    The solver and the referee count the shortfalls separately, so they must agree.
    """
    solution = solve(staff, availability, shifts, settings, need)
    report = validate(solution.roster, staff, availability, shifts, settings, need)
    assert report.passed, report.violations

    wages = {employee["employee_id"]: employee["wage_cents"] for employee in staff}
    assert solution.wage_cents == sum(
        wages[row["employee_id"]] * row["paid_hours"] for row in solution.roster
    )
    assert solution.short_penalty_cents == (
        settings["penalty_short_cents"] * sum(report.short.values())
    )
    assert solution.sup_penalty_cents == settings["penalty_sup_cents"] * len(report.supshort)
    assert solution.min_hours_penalty_cents == (
        settings["penalty_min_hours_cents"] * sum(report.minshort.values())
    )
    return solution, report


def worked(solution):
    """Return the chosen shifts as (day, shift_id) pairs."""
    return [(row["day"], row["shift_id"]) for row in solution.roster]


# --- Roster form and cost ---


def test_roster_row_and_costs():
    solution, _ = solve_and_check([person()], available(), [NIGHT], need_at((MON, 23)))
    assert solution.status == "OPTIMAL"
    assert solution.roster == [
        {
            "employee_id": "S01",
            "day": MON,
            "shift_id": "NIGHT",
            "start": 22,
            "end": 30,  # 06:00 on Tuesday
            "paid_hours": 8,
        }
    ]
    assert solution.wage_cents == 8 * 1500
    assert solution.short_penalty_cents == 0
    assert solution.sup_penalty_cents == 0
    assert solution.min_hours_penalty_cents == 0


def test_cheapest_person_gets_the_shift():
    staff = [person("S01", wage_cents=2000), person("S02", wage_cents=1900)]
    availability = available("S01") + available("S02")
    solution, _ = solve_and_check(staff, availability, [DAY], need_at((MON, 8)))
    assert [row["employee_id"] for row in solution.roster] == ["S02"]


@pytest.mark.parametrize("penalty, shifts_worked", [(11_999, 0), (12_001, 1)])
def test_penalty_from_settings_decides_if_a_shift_is_worth_it(penalty, shifts_worked):
    # The shift costs 8 x 1500 = 12000 cents and fixes one missing staff-hour.
    settings = SETTINGS | {"penalty_short_cents": penalty, "penalty_sup_cents": 0}
    solution, _ = solve_and_check([person()], available(), [DAY], need_at((MON, 8)), settings)
    assert len(solution.roster) == shifts_worked


# --- C1 coverage and C2 supervisor (soft) ---


def test_c1_one_worker_for_two_places_leaves_one_short():
    solution, report = solve_and_check(
        [person()], available(), [DAY], need_at((MON, 8), people=2)
    )
    assert report.short == {8: 1}
    assert solution.short_penalty_cents == 100_000


def test_c1_sunday_night_covers_monday_morning():
    solution, report = solve_and_check([person()], available(), [NIGHT], need_at((MON, 5)))
    assert worked(solution) == [(SUN, "NIGHT")]
    assert report.short == {}


def test_c2_without_supervisors_every_open_hour_is_penalised():
    need = need_at((MON, 8), (MON, 9), (MON, 10))
    solution, report = solve_and_check([person(is_supervisor=0)], available(), [DAY], need)
    assert report.short == {}
    assert report.supshort == [8, 9, 10]
    assert solution.sup_penalty_cents == 3 * 30_000


def test_c2_an_expensive_supervisor_is_chosen_over_a_cheap_worker():
    staff = [person("S01", wage_cents=2400), person("A01", wage_cents=1300, is_supervisor=0)]
    availability = available("S01") + available("A01")
    _, report = solve_and_check(staff, availability, [DAY], need_at((MON, 8)))
    assert report.supshort == []


# --- C3 availability ---


def test_c3_no_shift_on_a_day_without_availability():
    need = need_at((MON, 8), (TUE, 8))
    solution, _ = solve_and_check([person()], available(days=[TUE]), [DAY], need)
    assert worked(solution) == [(TUE, "DAY")]


@pytest.mark.parametrize(
    "window, shifts_worked",
    [
        ({"earliest_start": 8, "latest_end": 16}, 1),  # fits exactly
        ({"earliest_start": 9}, 0),
        ({"latest_end": 15}, 0),
    ],
)
def test_c3_the_whole_shift_must_fit_the_window(window, shifts_worked):
    solution, _ = solve_and_check([person()], available(**window), [DAY], need_at((MON, 10)))
    assert len(solution.roster) == shifts_worked


# --- C4 one shift per day ---


@pytest.mark.parametrize(
    "shifts, need",
    [
        ([DAY, LATE_DAY], need_at((MON, 10), people=2)),  # the shifts overlap
        ([EARLY, AFTERNOON], need_at((MON, 0), (MON, 16))),  # 12 h apart, so only C4 forbids it
    ],
)
def test_c4_only_one_shift_per_day(shifts, need):
    solution, report = solve_and_check([person()], available(), shifts, need)
    assert len(solution.roster) == 1
    assert sum(report.short.values()) == 1


# --- C5 rest ---


@pytest.mark.parametrize(
    "first_day, first, second_day, second, both_allowed",
    [
        (MON, EVENING, TUE, DAY, False),  # 10 h rest
        (MON, EVENING, TUE, LATE_DAY, True),  # exactly 11 h rest
        (MON, EVENING, TUE, EVENING, True),  # 16 h rest
        (SUN, NIGHT, MON, DAY, False),  # 2 h rest, across the end of the week
        (SUN, EVENING, MON, LATE_DAY, True),  # exactly 11 h rest, across the end of the week
        (SUN, NIGHT, MON, NIGHT, True),  # 16 h rest, across the end of the week
    ],
)
def test_c5_minimum_rest_between_shifts(first_day, first, second_day, second, both_allowed):
    # Someone is needed in the last hour of the first shift and the first hour of the
    # second. No other shift covers these hours, so the solver wants to use both.
    last_hour = 24 * first_day + first["start_hour"] + first["length_hours"] - 1
    need = need_at(divmod(last_hour % 168, 24), (second_day, second["start_hour"]))
    shifts = [first] if first == second else [first, second]
    solution, report = solve_and_check([person()], available(), shifts, need)
    if both_allowed:
        both = [(first_day, first["shift_id"]), (second_day, second["shift_id"])]
        assert sorted(worked(solution)) == sorted(both)
    else:
        assert len(solution.roster) == 1
        assert sum(report.short.values()) == 1


# --- C6 weekly hours ---


def test_c6_max_hours_is_never_exceeded():
    need = need_at((MON, 8), (TUE, 8))
    solution, _ = solve_and_check([person(max_hours=8)], available(), [DAY], need)
    assert len(solution.roster) == 1


def test_c6_below_min_hours_still_gives_a_roster():
    solution, report = solve_and_check(
        [person(min_hours=24)], available(days=[MON, WED]), [DAY], need_at()
    )
    assert worked(solution) == [(MON, "DAY"), (WED, "DAY")]
    assert report.minshort == {"S01": 8}
    assert solution.min_hours_penalty_cents == 8 * 20_000


# --- C7 days off ---


def test_c7_nobody_works_six_days():
    # Six short shifts are only 24 hours, so max_hours is not the reason.
    need = need_at(*((day, 16) for day in range(6)))
    solution, report = solve_and_check([person()], available(), [AFTERNOON], need)
    assert len(solution.roster) == 5
    assert sum(report.short.values()) == 1


# --- Sample datasets (SPEC section 10) ---


def read_inputs(dataset):
    """Return the inputs for solve(). A loader module will replace this later."""

    def numbers(table):
        return [
            {
                column: value if column.endswith("_id") else int(value)
                for column, value in row.items()
            }
            for row in read_rows(dataset, table)
        ]

    settings = read_settings(dataset)
    volumes = [float(row["volume"]) for row in read_rows(dataset, "demand")]
    return {
        "staff": numbers("staff"),
        "availability": numbers("availability"),
        "shifts": numbers("shifts"),
        "need": staff_requirements(volumes, settings),
        "settings": settings,
    }


@pytest.fixture(scope="module", params=DATASETS)
def solved(request):
    """Solve each dataset once and share the result between the tests below."""
    inputs = read_inputs(request.param)
    solution, report = solve_and_check(**inputs)
    return request.param, inputs, solution, report


def test_dataset_passes_the_referee_with_the_expected_shortfalls(solved):
    # The referee already checked the hard rules and the costs in solve_and_check().
    dataset, _, solution, report = solved
    if dataset == "cafe_stress":
        assert report.short
        assert report.supshort
        assert solution.short_penalty_cents > 0
    else:
        assert (report.short, report.supshort, report.minshort) == ({}, [], {})


def test_same_input_gives_the_same_roster(solved):
    _, inputs, first, _ = solved
    second = solve(**inputs)
    if first.status == second.status == "OPTIMAL":
        assert first.roster == second.roster
    else:
        pytest.skip("the time limit was reached, so the rosters may differ")


# --- Inputs and errors ---


def test_need_must_cover_the_whole_week():
    with pytest.raises(ValueError, match="168"):
        solve([person()], available(), [DAY], SETTINGS, [0] * 24)


def test_no_time_to_find_a_roster_is_a_clear_error():
    with pytest.raises(RuntimeError, match="higher time_limit_sec"):
        solve(**read_inputs("callcenter") | {"settings": SETTINGS | {"time_limit_sec": 0}})


def test_person_without_any_availability_gets_no_shifts():
    solution, report = solve_and_check([person(min_hours=8)], [], [DAY], need_at())
    assert solution.roster == []
    assert report.minshort == {"S01": 8}
