"""Tests for shiftsolver/baseline.py. The rules come from docs/SPEC.md, sections 6 and 9."""

import pytest

from shiftsolver.baseline import build_baseline
from shiftsolver.loader import load
from shiftsolver.model import solve
from shiftsolver.validate import validate
from test_datasets import DATA_FOLDER, DATASETS
from test_model import (
    AFTERNOON,
    DAY,
    EARLY,
    EVENING,
    LATE_DAY,
    MON,
    NIGHT,
    SETTINGS,
    SUN,
    TUE,
    WED,
    available,
    need_at,
    person,
)

MORNING = {"shift_id": "MORNING", "start_hour": 8, "length_hours": 4}


def worker(employee_id="A01", **values):
    """Return a person who is not a supervisor."""
    return person(employee_id, is_supervisor=0, **values)


def build_and_check(staff, availability, shifts, need, settings=SETTINGS):
    """Build the baseline, let the referee check it, and return the baseline and the report.

    The baseline and the referee count the shortfalls separately, so they must agree.
    """
    baseline = build_baseline(staff, availability, shifts, settings, need)
    report = validate(baseline.roster, staff, availability, shifts, settings, need)
    assert report.passed, report.violations

    wages = {employee["employee_id"]: employee["wage_cents"] for employee in staff}
    assert baseline.wage_cents == sum(
        wages[row["employee_id"]] * row["paid_hours"] for row in baseline.roster
    )
    assert baseline.short_penalty_cents == (
        settings["penalty_short_cents"] * sum(report.short.values())
    )
    assert baseline.sup_penalty_cents == settings["penalty_sup_cents"] * len(report.supshort)
    assert baseline.min_hours_penalty_cents == (
        settings["penalty_min_hours_cents"] * sum(report.minshort.values())
    )
    return baseline, report


def chosen(baseline):
    """Return the roster as (employee_id, day, shift_id)."""
    return [(row["employee_id"], row["day"], row["shift_id"]) for row in baseline.roster]


def test_roster_row_and_costs():
    baseline, _ = build_and_check([person()], available(), [NIGHT], need_at((MON, 23), people=2))
    assert baseline.roster == [
        {
            "employee_id": "S01",
            "day": MON,
            "shift_id": "NIGHT",
            "start": 22,
            "end": 30,  # 06:00 on Tuesday
            "paid_hours": 8,
        }
    ]
    assert baseline.wage_cents == 8 * 1500
    assert baseline.short_penalty_cents == 100_000
    assert baseline.sup_penalty_cents == 0
    assert baseline.min_hours_penalty_cents == 0


# --- Step 1: place supervisors ---


def test_step1_supervisor_comes_first_and_counts_as_staff():
    # If demand were covered first, cheap A01 would get the shift and S01 would be added.
    staff = [worker("A01", wage_cents=1300), person("S01", wage_cents=2400)]
    baseline, report = build_and_check(
        staff, available("A01") + available("S01"), [DAY], need_at((MON, 8))
    )
    assert chosen(baseline) == [("S01", MON, "DAY")]
    assert (report.short, report.supshort) == ({}, [])


def test_step1_hours_that_need_nobody_are_not_useful():
    # Both shifts cover the four open hours, but DAY also pays for four closed ones.
    need = need_at(*((MON, hour) for hour in range(8, 12)))
    baseline, _ = build_and_check([person()], available(), [DAY, MORNING], need)
    assert chosen(baseline) == [("S01", MON, "MORNING")]


def test_step1_hours_that_already_have_a_supervisor_are_not_useful():
    # S01 covers 8-12, so only 12:00 is left. LATE_DAY costs 8 paid hours for that one
    # hour, NOON only 4.
    noon = {"shift_id": "NOON", "start_hour": 12, "length_hours": 4}
    staff = [person("S01", wage_cents=1000), person("S02", wage_cents=1500)]
    availability = available("S01", latest_end=12) + available("S02", earliest_start=9)
    need = need_at(*((MON, hour) for hour in range(8, 13)))
    baseline, _ = build_and_check(staff, availability, [MORNING, LATE_DAY, noon], need)
    assert chosen(baseline) == [("S01", MON, "MORNING"), ("S02", MON, "NOON")]


def test_step1_an_hour_without_any_supervisor_is_left_and_the_next_one_is_filled():
    staff = [person("S01"), worker("A01")]
    availability = available("S01", days=[TUE]) + available("A01")
    baseline, report = build_and_check(staff, availability, [DAY], need_at((MON, 8), (TUE, 8)))
    assert chosen(baseline) == [("A01", MON, "DAY"), ("S01", TUE, "DAY")]
    assert report.supshort == [8]


# --- Step 2: cover demand ---


def test_step2_adds_people_until_the_need_is_reached():
    staff = [person("S01"), worker("A01"), worker("A02"), worker("A03")]
    availability = [row for employee in staff for row in available(employee["employee_id"])]
    baseline, report = build_and_check(staff, availability, [DAY], need_at((MON, 8), people=3))
    assert len(baseline.roster) == 3
    assert report.short == {}


def test_step2_cheapest_per_useful_hour_is_not_always_the_lowest_wage():
    # Needed 14-22. A01 costs less per hour but can only cover 3 of these 8 hours.
    staff = [worker("A01", wage_cents=1000), worker("A02", wage_cents=1500)]
    availability = available("A01", latest_end=17) + available("A02")
    need = need_at(*((MON, hour) for hour in range(14, 22)))
    baseline, _ = build_and_check(staff, availability, [LATE_DAY, EVENING], need)
    assert chosen(baseline) == [("A02", MON, "EVENING")]


def test_step2_an_hour_that_misses_three_people_is_still_one_useful_hour():
    # One person fills only one of the three places at 10:00. SHORT pays 2 hours for 2
    # useful ones, MORNING pays 4 hours for 3.
    short = {"shift_id": "SHORT", "start_hour": 8, "length_hours": 2}
    need = need_at((MON, 8), (MON, 9))
    need[10] = 3
    baseline, _ = build_and_check([worker()], available("A01"), [MORNING, short], need)
    assert chosen(baseline) == [("A01", MON, "SHORT")]


def test_step2_an_hour_nobody_can_fill_is_left_and_the_next_one_is_filled():
    baseline, report = build_and_check(
        [worker()], available("A01", days=[TUE]), [DAY], need_at((MON, 8), (TUE, 8))
    )
    assert chosen(baseline) == [("A01", TUE, "DAY")]
    assert report.short == {8: 1}


def test_step2_sunday_night_covers_monday_morning():
    baseline, report = build_and_check(
        [worker()], available("A01"), [NIGHT], need_at((MON, 5))
    )
    assert chosen(baseline) == [("A01", SUN, "NIGHT")]
    assert report.short == {}


# --- Step 3: fill contract minimums ---


def test_step3_gives_shifts_until_the_minimum_even_without_demand():
    staff = [worker("A01", min_hours=24), worker("A02", min_hours=0)]
    availability = available("A01") + available("A02")
    baseline, report = build_and_check(staff, availability, [DAY], need_at())
    assert chosen(baseline) == [("A01", day, "DAY") for day in (MON, TUE, WED)]
    assert report.minshort == {}


def test_step3_does_not_pay_for_more_hours_than_are_missing():
    # 12 hours are missing: 8 + 4 is cheaper than 8 + 8.
    baseline, _ = build_and_check(
        [worker(min_hours=12)], available("A01"), [DAY, AFTERNOON], need_at()
    )
    assert chosen(baseline) == [("A01", MON, "DAY"), ("A01", TUE, "AFTERNOON")]


def test_step3_hours_from_the_other_steps_count():
    baseline, _ = build_and_check(
        [worker(min_hours=8)], available("A01"), [DAY], need_at((WED, 8))
    )
    assert chosen(baseline) == [("A01", WED, "DAY")]


def test_step3_a_minimum_that_cannot_be_reached_is_reported():
    baseline, report = build_and_check(
        [worker(min_hours=24)], available("A01", days=[MON, WED]), [DAY], need_at()
    )
    assert len(baseline.roster) == 2
    assert report.minshort == {"A01": 8}


# --- Ties ---


def test_tie_same_price_the_option_with_more_useful_hours_wins():
    # On Tuesday A02 has worked less, but can only stay until 12:00. A01 can cover all day.
    availability = available("A01") + available("A02", days=[TUE], latest_end=12)
    need = need_at((MON, 8), *((TUE, hour) for hour in range(8, 16)))
    baseline, _ = build_and_check(
        [worker("A01"), worker("A02")], availability, [MORNING, DAY], need
    )
    assert chosen(baseline) == [("A01", MON, "MORNING"), ("A01", TUE, "DAY")]


def test_tie_same_price_the_person_with_the_fewest_hours_wins():
    staff = [worker("A01"), worker("A02")]
    availability = available("A01") + available("A02")
    baseline, _ = build_and_check(staff, availability, [DAY], need_at((MON, 8), (TUE, 8)))
    assert chosen(baseline) == [("A01", MON, "DAY"), ("A02", TUE, "DAY")]


# --- Hard rules: C3 availability, C4 one shift per day, C5 rest, C6 maximum, C7 days off ---
#
# Every rule is tried with a supervisor (step 1) and with another worker (step 2).

both_roles = pytest.mark.parametrize("is_supervisor", [1, 0])


@both_roles
@pytest.mark.parametrize(
    "window, shifts_worked",
    [
        ({"earliest_start": 8, "latest_end": 16}, 1),  # fits exactly
        ({"earliest_start": 9}, 0),
        ({"latest_end": 15}, 0),
        ({"days": [TUE]}, 0),
    ],
)
def test_c3_the_whole_shift_must_fit_the_window(window, shifts_worked, is_supervisor):
    baseline, _ = build_and_check(
        [person(is_supervisor=is_supervisor)], available(**window), [DAY], need_at((MON, 10))
    )
    assert len(baseline.roster) == shifts_worked


@both_roles
def test_c4_only_one_shift_per_day(is_supervisor):
    # The shifts are 12 h apart, so only C4 forbids working both.
    baseline, report = build_and_check(
        [person(is_supervisor=is_supervisor)],
        available(),
        [EARLY, AFTERNOON],
        need_at((MON, 0), (MON, 16)),
    )
    assert chosen(baseline) == [("S01", MON, "EARLY")]
    assert report.short == {16: 1}


@both_roles
@pytest.mark.parametrize(
    "first_day, first, second_day, second, both_allowed",
    [
        (MON, EVENING, TUE, DAY, False),  # 10 h rest
        (MON, EVENING, TUE, LATE_DAY, True),  # exactly 11 h rest
        (SUN, NIGHT, MON, DAY, False),  # 2 h rest, across the end of the week
        (SUN, EVENING, MON, DAY, False),  # 10 h rest, and Monday is filled before Sunday
        (SUN, EVENING, MON, LATE_DAY, True),  # exactly 11 h rest, across the end of the week
    ],
)
def test_c5_minimum_rest(first_day, first, second_day, second, both_allowed, is_supervisor):
    # Someone is needed in the last hour of the first shift and the first hour of the second.
    last_hour = 24 * first_day + first["start_hour"] + first["length_hours"] - 1
    need = need_at(divmod(last_hour % 168, 24), (second_day, second["start_hour"]))
    baseline, report = build_and_check(
        [person(is_supervisor=is_supervisor)], available(), [first, second], need
    )
    assert len(baseline.roster) == (2 if both_allowed else 1)
    assert sum(report.short.values()) == (0 if both_allowed else 1)


@both_roles
@pytest.mark.parametrize("max_hours, shifts_worked", [(15, 1), (16, 2)])
def test_c6_max_hours_is_never_exceeded(max_hours, shifts_worked, is_supervisor):
    baseline, _ = build_and_check(
        [person(max_hours=max_hours, is_supervisor=is_supervisor)],
        available(),
        [DAY],
        need_at((MON, 8), (TUE, 8)),
    )
    assert len(baseline.roster) == shifts_worked


def test_c6_max_hours_also_limits_step3():
    baseline, report = build_and_check(
        [worker(min_hours=10, max_hours=10)], available("A01"), [DAY], need_at()
    )
    assert len(baseline.roster) == 1
    assert report.minshort == {"A01": 2}


@both_roles
def test_c7_nobody_works_six_days(is_supervisor):
    # Six short shifts are only 24 hours, so max_hours is not the reason.
    need = need_at(*((day, 16) for day in range(6)))
    baseline, report = build_and_check(
        [person(is_supervisor=is_supervisor)], available(), [AFTERNOON], need
    )
    assert len(baseline.roster) == 5
    assert sum(report.short.values()) == 1


# --- Sample datasets (SPEC section 10) ---


@pytest.fixture(scope="module", params=DATASETS)
def built(request):
    """Build the baseline of each dataset once. build_and_check() also runs the referee."""
    inputs, _ = load(DATA_FOLDER / request.param)
    baseline, _ = build_and_check(**inputs)
    return inputs, baseline


def test_same_input_gives_the_same_roster_in_any_row_order(built):
    inputs, baseline = built
    assert build_baseline(**inputs) == baseline

    reversed_rows = {name: inputs[name][::-1] for name in ("staff", "availability", "shifts")}
    assert build_baseline(**inputs | reversed_rows) == baseline


def test_solver_is_never_worse_than_the_baseline(built):
    inputs, baseline = built
    solution = solve(**inputs)
    if solution.status != "OPTIMAL":
        pytest.skip("the time limit was reached, so the solver may be worse")
    assert total_cost(solution) <= total_cost(baseline)


def total_cost(result):
    return (
        result.wage_cents
        + result.short_penalty_cents
        + result.sup_penalty_cents
        + result.min_hours_penalty_cents
    )


# --- Inputs ---


def test_need_must_cover_the_whole_week():
    with pytest.raises(ValueError, match="168"):
        build_baseline([person()], available(), [DAY], SETTINGS, [0] * 24)
