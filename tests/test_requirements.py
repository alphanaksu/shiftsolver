"""Tests for shiftsolver/requirements.py. Expected values come from docs/SPEC.md."""

import math

import pytest

from shiftsolver.requirements import (
    cafe_need,
    callcenter_need,
    erlang_c,
    staff_requirements,
)


@pytest.mark.parametrize(
    "customers, expected",
    [
        (0, 2),  # open but empty: the minimum crew still works
        (35, 2),  # 35 / 20 = 1.75 -> 2
        (40, 2),  # exact division, no extra person
        (41, 3),  # one customer more needs one more person
        (60, 3),
        (80, 4),
    ],
)
def test_cafe_need_while_open(customers, expected):
    assert cafe_need(customers, hour=12) == expected


@pytest.mark.parametrize("hour, expected", [(6, 0), (7, 2), (18, 2), (19, 0)])
def test_cafe_opening_hours(hour, expected):
    # Open 07-19: hour 7 is the first open hour, hour 18 is the last one.
    assert cafe_need(0, hour, open_start=7, open_end=19) == expected


def test_cafe_ignores_floating_point_noise():
    # 21 / 1.4 is 15.000000000000002 in Python; the answer must stay 15.
    assert cafe_need(21, hour=12, customers_per_staff_hour=1.4) == 15


def test_cafe_small_week_needs_194_staff_hours():
    # Demand of the cafe_small dataset, SPEC section 10.1 (open 07-19).
    weekday = [30] * 2 + [35] * 3 + [60] * 2 + [30] * 3 + [25] * 2
    weekend = [30] * 3 + [55] * 2 + [80] * 3 + [40] * 4

    def staff_hours(day):
        return sum(
            cafe_need(customers, hour, open_start=7, open_end=19)
            for hour, customers in enumerate(day, start=7)
        )

    assert staff_hours(weekday) == 26
    assert staff_hours(weekend) == 32
    assert 5 * staff_hours(weekday) + 2 * staff_hours(weekend) == 194


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"customers": -1, "hour": 12}, "customers must be"),
        ({"customers": float("nan"), "hour": 12}, "customers must be"),
        ({"customers": 10, "hour": 24}, "hour must be"),
        ({"customers": 10, "hour": 5, "open_start": 7, "open_end": 19}, "closed at hour 5"),
        ({"customers": 10, "hour": 20, "open_start": 18, "open_end": 2}, "opening hours"),
        ({"customers": 10, "hour": 12, "customers_per_staff_hour": 0}, "above 0"),
        ({"customers": 10, "hour": 12, "min_staff_open": -1}, "min_staff_open"),
    ],
)
def test_cafe_rejects_bad_input(arguments, message):
    with pytest.raises(ValueError, match=message):
        cafe_need(**arguments)


# --- Call center ---


def test_erlang_c_worked_example():
    # SPEC section 4.2: 10 calls in progress on average, 14 agents.
    assert erlang_c(14, 10) == pytest.approx(0.1741, abs=0.0001)


@pytest.mark.parametrize("agents, load", [(1, 0.5), (3, 2.5), (14, 10), (60, 50)])
def test_erlang_c_matches_textbook_formula(agents, load):
    top = load**agents / math.factorial(agents) * agents / (agents - load)
    bottom = sum(load**k / math.factorial(k) for k in range(agents)) + top
    assert erlang_c(agents, load) == pytest.approx(top / bottom)


def test_erlang_c_needs_more_agents_than_load():
    with pytest.raises(ValueError, match="agents > load"):
        erlang_c(10, 10)


@pytest.mark.parametrize(
    "calls, expected",
    [
        (0, 0),
        (10, 5),
        (30, 8),
        (60, 12),
        (120, 20),  # the worked example: 14 on the phone -> 20 planned
        (156, 25),
        (200, 30),  # 21 / 0.70 is 30.000000000000004 in Python; must stay 30
        (600, 85),  # here the occupancy limit decides, not the waiting time
    ],
)
def test_callcenter_need(calls, expected):
    assert callcenter_need(calls) == expected


def test_callcenter_agents_before_shrinkage():
    assert callcenter_need(120, shrinkage=0) == 14


def test_occupancy_limit_adds_agents():
    # Answering quickly needs 57 agents; staying under 85% busy needs 59.
    assert callcenter_need(600, shrinkage=0, max_occupancy=1) == 57
    assert callcenter_need(600, shrinkage=0) == 59


def test_callcenter_handles_very_large_volume():
    # 100,000 calls = 8333.3 in progress; / 0.85 = 9804 agents; / 0.70 = 14006.
    assert callcenter_need(100_000) == 14006


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"calls": -1}, "calls must be"),
        ({"calls": float("inf")}, "calls must be"),
        ({"calls": 10, "aht_sec": 0}, "aht_sec"),
        ({"calls": 10, "sl_target": 1}, "sl_target"),
        ({"calls": 10, "sl_seconds": -1}, "sl_seconds"),
        ({"calls": 10, "max_occupancy": 0}, "max_occupancy"),
        ({"calls": 10, "shrinkage": 1}, "shrinkage"),
    ],
)
def test_callcenter_rejects_bad_input(arguments, message):
    with pytest.raises(ValueError, match=message):
        callcenter_need(**arguments)


# --- Whole week ---


def test_week_for_cafe():
    settings = {"mode": "cafe", "open_start": 7, "open_end": 19, "min_rest_hours": 11}
    day = [0] * 7 + [60] * 12 + [0] * 5
    assert staff_requirements(day * 7, settings) == ([0] * 7 + [3] * 12 + [0] * 5) * 7


def test_week_for_callcenter():
    # Demand of the callcenter dataset, SPEC section 10.2 (about 1300 staff-hours).
    monday = [10] * 6 + [39] * 3 + [78] * 8 + [39] * 5 + [10] * 2
    weekday = [10] * 6 + [30] * 3 + [60] * 8 + [30] * 5 + [10] * 2
    weekend = [10] * 8 + [20] * 12 + [10] * 4
    needs = staff_requirements(monday + weekday * 4 + weekend * 2, {"mode": "callcenter"})
    assert len(needs) == 168
    assert sum(needs[24:48]) == 200  # Tuesday
    assert sum(needs) == 1296


def test_week_uses_the_settings():
    needs = staff_requirements([120] * 168, {"mode": "callcenter", "shrinkage": 0})
    assert needs == [14] * 168


def test_week_rejects_wrong_length_and_mode():
    with pytest.raises(ValueError, match="expected 168"):
        staff_requirements([10] * 167, {"mode": "cafe"})
    with pytest.raises(ValueError, match="mode must be"):
        staff_requirements([10] * 168, {"mode": "bakery"})


def test_week_error_names_the_day_and_hour():
    volumes = [10] * 168
    volumes[24 + 5] = -1  # Tuesday 05:00
    with pytest.raises(ValueError, match="day 1, hour 5"):
        staff_requirements(volumes, {"mode": "callcenter"})
