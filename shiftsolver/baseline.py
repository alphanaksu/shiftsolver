"""Build a weekly roster like a manager would, one gap at a time (docs/SPEC.md, section 9).

This is the simple method that the solver is compared with. It is greedy: it takes the
choice that looks best now and never goes back to improve it. It uses no solver.
"""

from dataclasses import dataclass
from typing import NamedTuple

from shiftsolver.requirements import HOURS_PER_WEEK


@dataclass
class Baseline:
    """The result of build_baseline(). Money and penalty points are in cents."""

    roster: list  # rows in the form validate() expects
    wage_cents: int
    short_penalty_cents: int  # C1: missing staff-hours
    sup_penalty_cents: int  # C2: hours without a supervisor
    min_hours_penalty_cents: int  # C6: hours below min_hours


class Option(NamedTuple):
    """One shift that one person could work."""

    person: dict
    day: int
    shift: dict

    @property
    def hours(self):
        return self.shift["length_hours"]

    @property
    def start(self):
        """Hours since Monday 00:00."""
        return 24 * self.day + self.shift["start_hour"]

    @property
    def slots(self):
        """The hours of the week this shift covers. Sunday night continues on Monday."""
        return [hour % HOURS_PER_WEEK for hour in range(self.start, self.start + self.hours)]


class Week:
    """The roster so far, and what is still missing in it."""

    def __init__(self, staff, settings, need):
        self.min_rest = settings.get("min_rest_hours", 11)
        self.max_working_days = 7 - settings.get("min_days_off", 2)
        self.worked_by = {person["employee_id"]: [] for person in staff}
        self.missing_staff = list(need)  # people still missing in each hour
        self.missing_supervisor = [min(people, 1) for people in need]  # 1 = still missing

    def hours(self, person):
        return sum(option.hours for option in self.worked_by[person["employee_id"]])

    def missing_hours(self, person):
        """Hours this person is still below their contract minimum."""
        return max(0, person["min_hours"] - self.hours(person))

    def allows(self, option):
        """Return True if adding this shift breaks no hard rule (C4 to C7)."""
        own_shifts = self.worked_by[option.person["employee_id"]]
        return (
            all(option.day != other.day for other in own_shifts)  # C4
            and not any(_too_close(option, other, self.min_rest) for other in own_shifts)  # C5
            and self.hours(option.person) + option.hours <= option.person["max_hours"]  # C6
            and len(own_shifts) < self.max_working_days  # C7
        )

    def assign(self, option):
        self.worked_by[option.person["employee_id"]].append(option)
        for slot in option.slots:
            self.missing_staff[slot] = max(0, self.missing_staff[slot] - 1)
            if option.person["is_supervisor"] == 1:
                self.missing_supervisor[slot] = 0


def build_baseline(staff, availability, shifts, settings, need):
    """Return the greedy roster as a Baseline. The inputs are the same as for solve()."""
    if len(need) != HOURS_PER_WEEK:
        raise ValueError(f"expected need for {HOURS_PER_WEEK} hours, got {len(need)}")

    options = _list_options(staff, availability, shifts)
    week = Week(staff, settings, need)
    _place_supervisors(week, options)
    _cover_demand(week, options)
    _fill_contract_minimums(week, options, staff)

    chosen = [option for own_shifts in week.worked_by.values() for option in own_shifts]
    chosen.sort(key=lambda option: (option.person["employee_id"], option.day))
    missing_hours = sum(week.missing_hours(person) for person in staff)
    return Baseline(
        roster=[_roster_row(option) for option in chosen],
        wage_cents=sum(option.person["wage_cents"] * option.hours for option in chosen),
        short_penalty_cents=settings.get("penalty_short_cents", 100_000) * sum(week.missing_staff),
        sup_penalty_cents=settings.get("penalty_sup_cents", 30_000) * sum(week.missing_supervisor),
        min_hours_penalty_cents=settings.get("penalty_min_hours_cents", 20_000) * missing_hours,
    )


def _list_options(staff, availability, shifts):
    """C3: list only the shifts that fit the person's availability."""
    people = {person["employee_id"]: person for person in staff}
    return [
        Option(people[window["employee_id"]], window["day"], shift)
        for window in availability
        for shift in shifts
        if window["earliest_start"] <= shift["start_hour"]
        and shift["start_hour"] + shift["length_hours"] <= window["latest_end"]
    ]


# --- The three steps ---
#
# Steps 1 and 2 walk through the week once. An hour that nobody can fill is left as it is:
# every new shift only makes the hard rules tighter, so it could not be filled later either.


def _place_supervisors(week, options):
    """Step 1: try to put a supervisor in every hour that needs staff."""
    supervisors = [option for option in options if option.person["is_supervisor"] == 1]
    for slot in range(HOURS_PER_WEEK):
        if week.missing_supervisor[slot]:
            covering = [option for option in supervisors if slot in option.slots]
            best = _pick_best(
                week,
                covering,
                lambda option: sum(week.missing_supervisor[hour] for hour in option.slots),
            )
            if best:
                week.assign(best)


def _cover_demand(week, options):
    """Step 2: add people to every hour that is still short of staff."""
    for slot in range(HOURS_PER_WEEK):
        covering = [option for option in options if slot in option.slots]
        while week.missing_staff[slot]:
            best = _pick_best(
                week,
                covering,
                lambda option: sum(week.missing_staff[hour] > 0 for hour in option.slots),
            )
            if best is None:
                break
            week.assign(best)


def _fill_contract_minimums(week, options, staff):
    """Step 3: give extra shifts to people who are below their contract minimum."""
    for person in sorted(staff, key=lambda person: person["employee_id"]):
        own_options = [option for option in options if option.person is person]
        while missing := week.missing_hours(person):
            best = _pick_best(week, own_options, lambda option: min(option.hours, missing))
            if best is None:
                break
            week.assign(best)


def _pick_best(week, options, count_useful_hours):
    """Return the allowed option with the lowest wage per useful hour, or None.

    count_useful_hours says how many hours of an option help the current step. The other
    values only break ties, so the same input always gives the same roster.
    """

    def rank(option):
        useful_hours = count_useful_hours(option)
        return (
            option.person["wage_cents"] * option.hours / useful_hours,
            -useful_hours,  # more useful hours first
            week.hours(option.person),  # then whoever has worked least so far
            option.person["employee_id"],
            option.day,
            option.shift["start_hour"],
            option.shift["shift_id"],
        )

    allowed = [option for option in options if week.allows(option)]
    return min(allowed, key=rank, default=None)


# --- Small helpers ---


def _too_close(first, second, min_rest):
    """C5: return True if there is less than min_rest hours between two shifts.

    The week repeats, so either shift can come first.
    """
    first_to_second = (second.start - first.start) % HOURS_PER_WEEK
    second_to_first = (first.start - second.start) % HOURS_PER_WEEK
    return (
        first_to_second < first.hours + min_rest or second_to_first < second.hours + min_rest
    )


def _roster_row(option):
    """Return one roster row (SPEC section 8). An end of 30 means 06:00 on the next day."""
    return {
        "employee_id": option.person["employee_id"],
        "day": option.day,
        "shift_id": option.shift["shift_id"],
        "start": option.shift["start_hour"],
        "end": option.shift["start_hour"] + option.hours,
        "paid_hours": option.hours,
    }
