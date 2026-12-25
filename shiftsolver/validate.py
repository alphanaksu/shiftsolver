"""Check a finished roster against every rule (docs/SPEC.md, sections 6 and 8).

This is the referee. It does not know or care who made the roster, so it can
catch mistakes in the solver. Never import solver code here.

The violation messages are in Turkish, because app.py shows them.
"""

from dataclasses import dataclass
from typing import NamedTuple

from shiftsolver.requirements import HOURS_PER_WEEK


class Violation(NamedTuple):
    """One broken hard rule: the roster rows that break it, and why."""

    rows: list
    message: str


@dataclass
class Report:
    """The result of validate(). Slots are hours of the week, 0 = Monday 00:00."""

    violations: dict  # hard rules: {"V0": [Violation, ...], "V3": [...], ...}
    short: dict  # V1: {slot: number of missing staff}
    supshort: list  # V2: slots that need staff but have no supervisor
    minshort: dict  # V6: {employee_id: hours below min_hours}

    @property
    def passed(self):
        """True if no hard rule is broken. Soft shortfalls do not matter here."""
        return not any(self.violations.values())


class WorkedShift(NamedTuple):
    """One roster row with its real times, in hours since Monday 00:00.

    end can be above 168: a Sunday 22:00-06:00 shift runs from 166 to 174.
    """

    row: dict
    start: int
    end: int


def validate(roster, staff, availability, shifts, settings, need):
    """Check a roster and return a Report.

    roster: rows with employee_id, day, shift_id, start, end and paid_hours.
        start and end are hours of the day; 30 means 06:00 on the next day.
    staff, availability, shifts: rows with the CSV column names (SPEC section 3),
        with numbers as int, not text.
    settings: the settings.json values; missing ones use the SPEC defaults.
    need: staff needed in each of the 168 hours, from staff_requirements().
    """
    if len(need) != HOURS_PER_WEEK:
        raise ValueError(f"expected need for {HOURS_PER_WEEK} hours, got {len(need)}")

    min_rest = settings.get("min_rest_hours", 11)
    max_working_days = 7 - settings.get("min_days_off", 2)
    people = {person["employee_id"]: person for person in staff}
    templates = {shift["shift_id"]: shift for shift in shifts}
    windows = {(window["employee_id"], window["day"]): window for window in availability}

    # Broken rows fail V0 and are left out of all other checks.
    usable_rows, broken = _check_integrity(roster, people, templates)

    worked_by = {employee_id: [] for employee_id in people}
    for row in usable_rows:
        template = templates[row["shift_id"]]
        start = 24 * row["day"] + template["start_hour"]
        end = start + template["length_hours"]
        worked_by[row["employee_id"]].append(WorkedShift(row, start, end))

    violations = {"V0": broken, "V3": [], "V4": [], "V5": [], "V6": [], "V7": []}
    minshort = {}
    for employee_id, worked in worked_by.items():
        person = people[employee_id]
        hours = sum(shift.end - shift.start for shift in worked)

        violations["V3"] += _check_availability(worked, windows)
        violations["V4"] += _check_one_shift_per_day(worked)
        violations["V5"] += _check_rest(worked, min_rest)
        violations["V6"] += _check_max_hours(worked, hours, person["max_hours"])
        violations["V7"] += _check_days_off(worked, max_working_days)

        if hours < person["min_hours"]:
            minshort[employee_id] = person["min_hours"] - hours

    short, supshort = _count_coverage(worked_by, people, need)
    return Report(violations, short, supshort, minshort)


def _check_integrity(roster, people, templates):
    """V0: split the roster into usable rows and violations."""
    usable_rows = []
    violations = []
    seen = set()
    for row in roster:
        key = (row["employee_id"], row["day"], row["shift_id"])
        if row["employee_id"] not in people:
            violations.append(Violation([row], f"bilinmeyen çalışan: {row['employee_id']!r}"))
        elif row["shift_id"] not in templates:
            violations.append(Violation([row], f"bilinmeyen vardiya: {row['shift_id']!r}"))
        elif row["day"] not in range(7):
            message = f"day 0 ile 6 arasında olmalı, {row['day']!r} yazılmış"
            violations.append(Violation([row], message))
        elif key in seen:
            violations.append(Violation([row], "aynı satır birden fazla kez yazılmış"))
        elif wrong_hours := _compare_hours(row, templates[row["shift_id"]]):
            violations.append(Violation([row], wrong_hours))
        else:
            seen.add(key)
            usable_rows.append(row)
    return usable_rows, violations


def _compare_hours(row, template):
    """Describe every hour column that differs from the shift list ("" if none).

    A missing column shows up as None, so it counts as different.
    """
    expected = {
        "start": template["start_hour"],
        "end": template["start_hour"] + template["length_hours"],
        "paid_hours": template["length_hours"],
    }
    return ", ".join(
        f"{column} için {row.get(column)!r} yazılmış, ama vardiya listesinde {value}"
        for column, value in expected.items()
        if row.get(column) != value
    )


def _check_availability(worked, windows):
    """V3: every shift must fit inside the window of the day it starts."""
    violations = []
    for shift in worked:
        window = windows.get((shift.row["employee_id"], shift.row["day"]))
        if window is None:
            violations.append(Violation([shift.row], "çalışan bu gün için uygun değil"))
            continue

        midnight = 24 * shift.row["day"]
        start, end = shift.start - midnight, shift.end - midnight
        earliest, latest = window["earliest_start"], window["latest_end"]
        if start < earliest or end > latest:
            message = f"vardiya {start}-{end}, ama çalışan {earliest}-{latest} arasında uygun"
            violations.append(Violation([shift.row], message))
    return violations


def _check_one_shift_per_day(worked):
    """V4: nobody starts two shifts on the same day."""
    rows_by_day = {}
    for shift in worked:
        rows_by_day.setdefault(shift.row["day"], []).append(shift.row)
    return [
        Violation(rows, f"aynı gün {len(rows)} vardiya var")
        for rows in rows_by_day.values()
        if len(rows) > 1
    ]


def _check_rest(worked, min_rest):
    """V5: enough rest after every shift, also from Sunday to the next Monday."""
    violations = []
    in_order = sorted(worked, key=lambda shift: shift.start)
    # The week repeats, so the last shift is followed by the first one again.
    for current, following in zip(in_order, in_order[1:] + in_order[:1]):
        rest = following.start - current.end
        if following is in_order[0]:
            rest += HOURS_PER_WEEK
        if rest < min_rest:
            found = f"{rest} saat dinlenme" if rest >= 0 else f"{-rest} saat çakışma"
            message = f"{found} var, en az {min_rest} saat dinlenme olmalı"
            violations.append(Violation([current.row, following.row], message))
    return violations


def _check_max_hours(worked, hours, max_hours):
    """V6 (hard part): nobody works more than max_hours."""
    if hours <= max_hours:
        return []
    message = f"{hours} saat çalışıyor, en fazla {max_hours} saat olmalı"
    return [Violation([shift.row for shift in worked], message)]


def _check_days_off(worked, max_working_days):
    """V7: a shift counts as work on the day it starts."""
    working_days = len({shift.row["day"] for shift in worked})
    if working_days <= max_working_days:
        return []
    message = f"{working_days} gün çalışıyor, en fazla {max_working_days} gün olmalı"
    return [Violation([shift.row for shift in worked], message)]


def _count_coverage(worked_by, people, need):
    """V1 and V2: find the hours with missing staff or without a supervisor."""
    # Sets, so that a person with two overlapping shifts still counts as one.
    on_duty = [set() for _ in range(HOURS_PER_WEEK)]
    for employee_id, worked in worked_by.items():
        for shift in worked:
            for hour in range(shift.start, shift.end):
                on_duty[hour % HOURS_PER_WEEK].add(employee_id)  # Sunday night -> Monday

    supervisors = {name for name, person in people.items() if person["is_supervisor"] == 1}

    short = {}
    supshort = []
    for slot in range(HOURS_PER_WEEK):
        missing = need[slot] - len(on_duty[slot])
        if missing > 0:
            short[slot] = missing
        if need[slot] > 0 and not on_duty[slot] & supervisors:
            supshort.append(slot)
    return short, supshort
