"""Tests for shiftsolver/validate.py. The rules come from docs/SPEC.md, section 6."""

import pytest

from shiftsolver.validate import validate

MON, TUE, WED, THU, FRI, SAT, SUN = range(7)

SETTINGS = {"min_rest_hours": 11, "min_days_off": 2}

# (start_hour, length_hours) of every shift used in these tests.
TIMES = {
    "EARLY": (0, 4),
    "DAY": (8, 8),
    "LATE_DAY": (9, 8),
    "AFTERNOON": (16, 4),
    "EVENING": (14, 8),
    "NIGHT": (22, 8),
}
SHIFTS = [
    {"shift_id": name, "start_hour": start, "length_hours": length}
    for name, (start, length) in TIMES.items()
]


def person(employee_id, min_hours=0, max_hours=40, is_supervisor=0):
    return {
        "employee_id": employee_id,
        "wage_cents": 1500,
        "min_hours": min_hours,
        "max_hours": max_hours,
        "is_supervisor": is_supervisor,
    }


def available(employee_id, days=range(7), earliest_start=0, latest_end=48):
    return [
        {
            "employee_id": employee_id,
            "day": day,
            "earliest_start": earliest_start,
            "latest_end": latest_end,
        }
        for day in days
    ]


def row(employee_id, day, shift_id):
    """Return one correct roster row."""
    start, length = TIMES[shift_id]
    return {
        "employee_id": employee_id,
        "day": day,
        "shift_id": shift_id,
        "start": start,
        "end": start + length,
        "paid_hours": length,
    }


def need_in(slots, people=1):
    """Return 168 hourly needs: the given number of people in the given slots, else 0."""
    return [people if slot in slots else 0 for slot in range(168)]


STAFF = [person("S01", is_supervisor=1), person("A01")]
ALWAYS = available("S01") + available("A01")


def check(roster, staff=STAFF, availability=ALWAYS, need=None):
    return validate(roster, staff, availability, SHIFTS, SETTINGS, need or need_in([]))


def failed_checks(report):
    return [name for name, violations in report.violations.items() if violations]


# --- Valid rosters ---


def test_valid_roster_has_nothing_to_report():
    weekdays = [MON, TUE, WED, THU, FRI]
    roster = [row(who, day, "DAY") for who in ("S01", "A01") for day in weekdays]
    open_slots = [24 * day + hour for day in weekdays for hour in range(8, 16)]

    # Both people work exactly 40 hours on 5 days, so this also tests the limits.
    report = check(roster, need=need_in(open_slots, people=2))

    assert report.passed
    assert failed_checks(report) == []
    assert report.short == {}
    assert report.supshort == []
    assert report.minshort == {}


def test_empty_roster_breaks_no_hard_rule():
    staff = [person("S01", min_hours=24, is_supervisor=1)]
    report = check([], staff=staff, need=need_in([8, 9], people=2))
    assert report.passed
    assert report.short == {8: 2, 9: 2}
    assert report.supshort == [8, 9]
    assert report.minshort == {"S01": 24}


# --- V0 integrity ---


@pytest.mark.parametrize(
    "change, message",
    [
        ({"employee_id": "X99"}, "bilinmeyen çalışan: 'X99'"),
        ({"shift_id": "X99"}, "bilinmeyen vardiya: 'X99'"),
        ({"day": 7}, "day 0 ile 6 arasında olmalı, 7 yazılmış"),
        ({"start": 7}, "start için 7 yazılmış, ama vardiya listesinde 8"),
        ({"end": 17}, "end için 17 yazılmış, ama vardiya listesinde 16"),
        ({"paid_hours": 9}, "paid_hours için 9 yazılmış, ama vardiya listesinde 8"),
    ],
)
def test_v0_broken_row_fails_and_is_left_out(change, message):
    broken = row("S01", MON, "DAY") | change  # | returns a copy with the change
    report = check([broken], need=need_in([8]))
    assert not report.passed
    assert failed_checks(report) == ["V0"]
    assert report.violations["V0"] == [([broken], message)]
    assert report.short == {8: 1}  # a broken row does not cover anything


def test_v0_missing_hours_column_fails():
    broken = row("S01", MON, "DAY")
    del broken["paid_hours"]
    assert failed_checks(check([broken])) == ["V0"]


def test_v0_night_shift_ends_at_hour_30():
    night = row("S01", MON, "NIGHT")
    assert night["end"] == 30
    assert check([night]).passed
    assert failed_checks(check([night | {"end": 6}])) == ["V0"]


def test_v0_duplicate_row_fails_and_counts_once():
    roster = [row("S01", MON, "DAY"), row("S01", MON, "DAY")]
    report = check(roster, need=need_in([8], people=2))
    assert failed_checks(report) == ["V0"]
    assert report.violations["V0"] == [([roster[1]], "aynı satır birden fazla kez yazılmış")]
    assert report.short == {8: 1}


# --- V1 coverage and V2 supervisor (soft) ---


def test_v1_missing_staff_is_reported_but_does_not_fail():
    report = check([row("S01", MON, "DAY")], need=need_in([8], people=2))
    assert report.passed
    assert report.short == {8: 1}


def test_v1_sunday_night_covers_monday_morning():
    # Monday 05:00 (slot 5) is covered, 06:00 (slot 6) is not.
    report = check([row("S01", SUN, "NIGHT")], need=need_in([5, 6]))
    assert report.short == {6: 1}


def test_v2_hours_without_supervisor_are_reported_but_do_not_fail():
    report = check([row("A01", MON, "DAY")], need=need_in([8, 9]))
    assert report.passed
    assert report.short == {}
    assert report.supshort == [8, 9]  # the other hours need nobody, so no supervisor either


# --- V3 availability ---


@pytest.mark.parametrize(
    "availability, message",
    [
        (available("S01", days=[TUE]), "çalışan bu gün için uygun değil"),  # no Monday row
        (
            available("S01", earliest_start=9),
            "vardiya 8-16, ama çalışan 9-48 arasında uygun",
        ),
        (available("S01", latest_end=15), "vardiya 8-16, ama çalışan 0-15 arasında uygun"),
    ],
)
def test_v3_shift_outside_the_window_fails(availability, message):
    monday = row("S01", MON, "DAY")
    report = check([monday], availability=availability)
    assert failed_checks(report) == ["V3"]
    assert report.violations["V3"] == [([monday], message)]


def test_v3_shift_that_exactly_fits_is_allowed():
    window = available("S01", earliest_start=8, latest_end=16)
    assert check([row("S01", MON, "DAY")], availability=window).passed


@pytest.mark.parametrize("latest_end, passes", [(30, True), (29, False), (24, False)])
def test_v3_night_shift_needs_a_window_past_midnight(latest_end, passes):
    # Only the start day matters: there is no window for Tuesday.
    window = available("S01", days=[MON], latest_end=latest_end)
    assert check([row("S01", MON, "NIGHT")], availability=window).passed == passes


# --- V4 one shift per day ---


def test_v4_two_shifts_on_one_day_fail():
    # 00-04 and 16-20 have 12 hours in between, so only V4 is broken.
    roster = [row("S01", MON, "EARLY"), row("S01", MON, "AFTERNOON")]
    report = check(roster)
    assert failed_checks(report) == ["V4"]
    assert report.violations["V4"] == [(roster, "aynı gün 2 vardiya var")]


def test_overlapping_shifts_count_as_one_person():
    roster = [row("S01", MON, "DAY"), row("S01", MON, "LATE_DAY")]
    report = check(roster, need=need_in([10], people=2))
    assert failed_checks(report) == ["V4", "V5"]
    message = "7 saat çakışma var, en az 11 saat dinlenme olmalı"  # 08-16 and 09-17
    assert report.violations["V5"] == [(roster, message)]
    assert report.short == {10: 1}


# --- V5 rest ---


def test_v5_evening_then_morning_fails():
    evening, morning = row("S01", MON, "EVENING"), row("S01", TUE, "DAY")
    report = check([morning, evening])  # the order of the rows does not matter
    assert failed_checks(report) == ["V5"]
    message = "10 saat dinlenme var, en az 11 saat dinlenme olmalı"
    assert report.violations["V5"] == [([evening, morning], message)]


def test_v5_exactly_the_minimum_rest_is_allowed():
    # Monday until 22:00, Tuesday from 09:00: exactly 11 hours.
    assert check([row("S01", MON, "EVENING"), row("S01", TUE, "LATE_DAY")]).passed


def test_v5_evening_then_evening_is_allowed():
    assert check([row("S01", MON, "EVENING"), row("S01", TUE, "EVENING")]).passed


def test_v5_sunday_night_then_monday_morning_fails():
    # Sunday's night shift ends on Monday 06:00, two hours before the day shift.
    monday, sunday = row("S01", MON, "DAY"), row("S01", SUN, "NIGHT")
    report = check([monday, sunday])
    assert failed_checks(report) == ["V5"]
    message = "2 saat dinlenme var, en az 11 saat dinlenme olmalı"
    assert report.violations["V5"] == [([sunday, monday], message)]


def test_v5_sunday_night_then_monday_night_is_allowed():
    assert check([row("S01", MON, "NIGHT"), row("S01", SUN, "NIGHT")]).passed


# --- V6 weekly hours ---


def test_v6_more_than_max_hours_fails():
    roster = [row("A01", MON, "DAY"), row("A01", TUE, "DAY")]
    report = check(roster, staff=[person("A01", max_hours=15)])
    assert failed_checks(report) == ["V6"]
    assert report.violations["V6"] == [(roster, "16 saat çalışıyor, en fazla 15 saat olmalı")]


def test_v6_below_min_hours_is_reported_but_does_not_fail():
    roster = [row("A01", MON, "DAY"), row("A01", TUE, "DAY")]
    report = check(roster, staff=[person("A01", min_hours=24)])
    assert report.passed
    assert report.minshort == {"A01": 8}


# --- V7 days off ---


def test_v7_six_working_days_fail():
    # Six short shifts are only 24 hours, so max_hours is not broken.
    roster = [row("S01", day, "AFTERNOON") for day in range(6)]
    report = check(roster)
    assert failed_checks(report) == ["V7"]
    assert report.violations["V7"] == [(roster, "6 gün çalışıyor, en fazla 5 gün olmalı")]


# --- Inputs ---


def test_need_must_cover_the_whole_week():
    with pytest.raises(ValueError, match="168"):
        check([], need=[0] * 24)
