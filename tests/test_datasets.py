"""Tests for the sample datasets in data/. The rules come from docs/SPEC.md, sections 3 and 10."""

import csv
import json
from pathlib import Path

import pytest

from shiftsolver.requirements import staff_requirements

DATA_FOLDER = Path(__file__).parent.parent / "data"
DATASETS = ["cafe_small", "callcenter", "cafe_stress"]
CAFES = ["cafe_small", "cafe_stress"]

COLUMNS = {
    "demand": ["day", "hour", "volume"],
    "staff": ["employee_id", "wage_cents", "min_hours", "max_hours", "is_supervisor"],
    "availability": ["employee_id", "day", "earliest_start", "latest_end"],
    "shifts": ["shift_id", "start_hour", "length_hours"],
}


def read_settings(dataset):
    return json.loads((DATA_FOLDER / dataset / "settings.json").read_text(encoding="utf-8"))


def read_rows(dataset, table):
    """Return the rows of one CSV file as a list of dictionaries (all values are text)."""
    with open(DATA_FOLDER / dataset / f"{table}.csv", newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def weekly_need(dataset):
    volumes = [float(row["volume"]) for row in read_rows(dataset, "demand")]
    return sum(staff_requirements(volumes, read_settings(dataset)))


# --- File formats (SPEC section 3) ---


@pytest.mark.parametrize("dataset", DATASETS)
@pytest.mark.parametrize("table", COLUMNS)
def test_columns_match_the_spec(dataset, table):
    assert list(read_rows(dataset, table)[0]) == COLUMNS[table]


@pytest.mark.parametrize("dataset", DATASETS)
def test_demand_has_every_hour_of_the_week_once_and_in_order(dataset):
    rows = read_rows(dataset, "demand")
    slots = [(int(row["day"]), int(row["hour"])) for row in rows]
    assert len(slots) == 168
    assert slots == [(day, hour) for day in range(7) for hour in range(24)]
    assert all(float(row["volume"]) >= 0 for row in rows)


@pytest.mark.parametrize("dataset", CAFES)
def test_cafe_has_no_customers_while_closed(dataset):
    settings = read_settings(dataset)
    for row in read_rows(dataset, "demand"):
        if not settings["open_start"] <= int(row["hour"]) < settings["open_end"]:
            assert float(row["volume"]) == 0


@pytest.mark.parametrize("dataset", DATASETS)
def test_staff_rows_are_valid(dataset):
    staff = read_rows(dataset, "staff")
    ids = [person["employee_id"] for person in staff]
    assert len(ids) == len(set(ids))  # a set drops duplicates
    for person in staff:
        assert int(person["wage_cents"]) > 0
        assert 0 <= int(person["min_hours"]) <= int(person["max_hours"])
        assert person["is_supervisor"] in ("0", "1")


@pytest.mark.parametrize("dataset", DATASETS)
def test_availability_rows_are_valid(dataset):
    known_ids = {person["employee_id"] for person in read_rows(dataset, "staff")}
    rows = read_rows(dataset, "availability")
    person_days = [(row["employee_id"], row["day"]) for row in rows]
    assert len(person_days) == len(set(person_days))  # one window per person per day
    assert {row["employee_id"] for row in rows} == known_ids  # nobody unknown, nobody forgotten
    for row in rows:
        assert 0 <= int(row["day"]) <= 6
        assert 0 <= int(row["earliest_start"]) <= 23
        assert int(row["earliest_start"]) < int(row["latest_end"]) <= 48


@pytest.mark.parametrize("dataset", DATASETS)
def test_shift_rows_are_valid(dataset):
    shifts = read_rows(dataset, "shifts")
    ids = [shift["shift_id"] for shift in shifts]
    assert len(ids) == len(set(ids))
    for shift in shifts:
        assert 0 <= int(shift["start_hour"]) <= 23
        assert 1 <= int(shift["length_hours"]) <= 12


# --- Contents (SPEC section 10) ---


@pytest.mark.parametrize(
    "dataset, expected",
    [("cafe_small", 194), ("callcenter", 1296), ("cafe_stress", 237)],
)
def test_weekly_need(dataset, expected):
    assert weekly_need(dataset) == expected


@pytest.mark.parametrize(
    "dataset, people, supervisors, capacity",
    [("cafe_small", 8, 3, 260), ("callcenter", 40, 6, 1440), ("cafe_stress", 6, 2, 200)],
)
def test_team_size_and_capacity(dataset, people, supervisors, capacity):
    staff = read_rows(dataset, "staff")
    assert len(staff) == people
    assert sum(int(person["is_supervisor"]) for person in staff) == supervisors
    assert sum(int(person["max_hours"]) for person in staff) == capacity


def test_only_the_stress_cafe_has_too_little_staff():
    def capacity(dataset):
        return sum(int(person["max_hours"]) for person in read_rows(dataset, "staff"))

    assert capacity("cafe_small") >= weekly_need("cafe_small")
    assert capacity("callcenter") >= weekly_need("callcenter")
    assert capacity("cafe_stress") < weekly_need("cafe_stress")


def test_availability_exceptions():
    def windows(dataset, employee_id):
        return {
            int(row["day"]): (int(row["earliest_start"]), int(row["latest_end"]))
            for row in read_rows(dataset, "availability")
            if row["employee_id"] == employee_id
        }

    # S06 is a student: afternoons only from Monday to Friday.
    student = windows("cafe_small", "S06")
    assert all(student[day] == (14, 19) for day in range(5))
    assert student[5] == student[6] == (7, 19)

    # In the stress cafe S02 does not work on Saturday (5) and Sunday (6).
    assert set(windows("cafe_stress", "S02")) == {0, 1, 2, 3, 4}

    # Part-time agents start at 16:00 or later on weekdays.
    part_timer = windows("callcenter", "A25")
    assert all(part_timer[day] == (16, 48) for day in range(5))
    assert part_timer[5] == part_timer[6] == (0, 48)
