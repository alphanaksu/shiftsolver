"""Tests for shiftsolver/coverage.py. The rules come from docs/SPEC.md, section 8 items 2 and 3."""

import pytest

from shiftsolver.baseline import build_baseline
from shiftsolver.coverage import measure_coverage
from shiftsolver.loader import load
from shiftsolver.model import solve
from shiftsolver.validate import validate
from test_datasets import DATA_FOLDER, DATASETS
from test_validate import MON, SUN, TUE, need_in, person, row

# S01 and S02 are supervisors, A01 is not. A DAY shift runs from 8 to 16, a NIGHT shift 22 to 6.
STAFF = [person("S01", is_supervisor=1), person("S02", is_supervisor=1), person("A01")]


def scheduled_slots(roster):
    """Return {slot: people on duty} without the hours in which nobody works."""
    hours = measure_coverage(roster, STAFF, need_in([])).hours
    return {hour["t"]: hour["scheduled"] for hour in hours if hour["scheduled"]}


# --- The hourly table ---


def test_there_is_one_row_for_every_hour_of_the_week():
    hours = measure_coverage([row("S01", MON, "DAY")], STAFF, need_in([8], people=2)).hours
    assert [hour["t"] for hour in hours] == list(range(168))
    assert hours[8] == {
        "t": 8,
        "need": 2,
        "scheduled": 1,
        "short": 1,
        "over": 0,
        "supervisors_on_duty": 1,
    }


@pytest.mark.parametrize(
    "need, scheduled, short, over",
    [
        (2, 2, 0, 0),  # exactly covered
        (3, 2, 1, 0),  # one person missing
        (3, 0, 3, 0),  # nobody is there
        (1, 3, 0, 2),  # two people too many
        (0, 0, 0, 0),  # closed
        (0, 1, 0, 1),  # someone works although nobody is needed
    ],
)
def test_short_and_over(need, scheduled, short, over):
    roster = [row(who["employee_id"], TUE, "DAY") for who in STAFF[:scheduled]]
    slot = 24 * TUE + 8
    hour = measure_coverage(roster, STAFF, need_in([slot], people=need)).hours[slot]
    assert (hour["scheduled"], hour["short"], hour["over"]) == (scheduled, short, over)


def test_a_shift_covers_its_own_hours_only():
    assert scheduled_slots([row("A01", MON, "DAY")]) == {slot: 1 for slot in range(8, 16)}


def test_night_shift_covers_the_next_morning():
    # Monday 22:00 to Tuesday 06:00.
    assert scheduled_slots([row("A01", MON, "NIGHT")]) == {slot: 1 for slot in range(22, 30)}


def test_sunday_night_covers_monday_morning():
    monday_morning = list(range(0, 6))
    assert scheduled_slots([row("A01", SUN, "NIGHT")]) == {
        slot: 1 for slot in [*monday_morning, 166, 167]
    }


@pytest.mark.parametrize(
    "people, supervisors", [([], 0), (["A01"], 0), (["A01", "S01"], 1), (["S01", "S02"], 2)]
)
def test_supervisors_on_duty(people, supervisors):
    roster = [row(who, MON, "DAY") for who in people]
    hour = measure_coverage(roster, STAFF, need_in([8])).hours[8]
    assert (hour["scheduled"], hour["supervisors_on_duty"]) == (len(people), supervisors)


# --- The numbers for the whole week ---


def test_totals_and_percentage():
    # S01 works 8 to 16. Two people are needed at 8 and 9, one at 10, 11 and 12, nobody later.
    need = [2 if slot in (8, 9) else 1 if slot in (10, 11, 12) else 0 for slot in range(168)]
    coverage = measure_coverage([row("S01", MON, "DAY")], STAFF, need)
    assert coverage.total_short == 2
    assert coverage.total_over == 3  # 13, 14 and 15
    assert coverage.open_hours == 5
    assert coverage.covered_hours == 3
    assert coverage.covered_percent == pytest.approx(60)


def test_percentage_ignores_extra_people_and_missing_supervisors():
    extra = measure_coverage([row(who, MON, "DAY") for who in ("S01", "A01")], STAFF, need_in([8]))
    assert extra.covered_percent == 100
    no_supervisor = measure_coverage([row("A01", MON, "DAY")], STAFF, need_in([8]))
    assert no_supervisor.covered_percent == 100


def test_percentage_is_0_if_someone_is_missing_in_every_open_hour():
    # One of two people is there, but an hour counts as covered only if nobody is missing.
    coverage = measure_coverage([row("S01", MON, "DAY")], STAFF, need_in([8, 9], people=2))
    assert coverage.covered_percent == 0


def test_there_is_no_percentage_if_nobody_is_needed_all_week():
    coverage = measure_coverage([], STAFF, need_in([]))
    assert coverage.open_hours == 0
    assert coverage.covered_percent is None


def test_hours_of_every_employee():
    staff = [person("S01", min_hours=24, is_supervisor=1), person("A01", min_hours=8, max_hours=20)]
    # The night shift counts in full, although most of it is on Monday.
    roster = [row("S01", TUE, "DAY"), row("S01", SUN, "NIGHT")]
    assert measure_coverage(roster, staff, need_in([])).employees == [
        {"employee_id": "S01", "hours": 16, "min_hours": 24, "max_hours": 40},
        {"employee_id": "A01", "hours": 0, "min_hours": 8, "max_hours": 20},
    ]


# --- Sample datasets (SPEC section 10) ---


@pytest.mark.parametrize("make_roster", [build_baseline, solve])
@pytest.mark.parametrize("dataset", DATASETS)
def test_datasets_agree_with_the_referee(dataset, make_roster):
    """Several rosters can be equally good, so this tests relations and no exact numbers."""
    inputs, _ = load(DATA_FOLDER / dataset)
    roster = make_roster(**inputs).roster
    report = validate(roster, **inputs)
    coverage = measure_coverage(roster, inputs["staff"], inputs["need"])

    hours = coverage.hours
    assert [hour["need"] for hour in hours] == inputs["need"]
    assert all(hour["scheduled"] == hour["need"] - hour["short"] + hour["over"] for hour in hours)
    assert sum(hour["scheduled"] for hour in hours) == sum(row["paid_hours"] for row in roster)

    # The referee counts the shortfalls separately, so both must find the same ones.
    assert {hour["t"]: hour["short"] for hour in hours if hour["short"]} == report.short
    without_supervisor = [
        hour["t"] for hour in hours if hour["need"] and not hour["supervisors_on_duty"]
    ]
    assert without_supervisor == report.supshort
    assert coverage.covered_hours == coverage.open_hours - len(report.short)
    assert report.minshort == {
        person["employee_id"]: person["min_hours"] - person["hours"]
        for person in coverage.employees
        if person["hours"] < person["min_hours"]
    }


# --- Inputs ---


def test_need_must_cover_the_whole_week():
    with pytest.raises(ValueError, match="168"):
        measure_coverage([], STAFF, [0] * 24)
