"""Find the cheapest weekly roster with CP-SAT (docs/SPEC.md, sections 5 to 8).

Hard rules can never be broken. Soft rules can, but every missing hour adds a
penalty to the cost. Penalties are points that show priority, not real money.
"""

from dataclasses import dataclass
from typing import NamedTuple

from ortools.sat.python import cp_model

from shiftsolver.requirements import HOURS_PER_WEEK


@dataclass
class Solution:
    """The result of solve(). Money and penalty points are in cents."""

    status: str  # "OPTIMAL" = proven cheapest, "FEASIBLE" = time ran out before the proof
    roster: list  # rows in the form validate() expects
    wage_cents: int
    short_penalty_cents: int  # C1: missing staff-hours
    sup_penalty_cents: int  # C2: hours without a supervisor
    min_hours_penalty_cents: int  # C6: hours below min_hours
    solve_seconds: float


class NoRosterError(RuntimeError):
    """There is no roster to return. The message is in Turkish, because app.py shows it."""


class Option(NamedTuple):
    """One shift that one person could work, and the solver's yes/no decision about it."""

    person: dict
    day: int
    shift: dict
    start: int  # hours since Monday 00:00
    chosen: cp_model.IntVar  # x[e,i] in the SPEC: 1 = works this shift, 0 = does not

    @property
    def hours(self):
        return self.shift["length_hours"]


class SoftRule(NamedTuple):
    """amount should reach target; missing is how far it may stay below."""

    amount: cp_model.LinearExprT
    target: int
    missing: cp_model.IntVar


def solve(staff, availability, shifts, settings, need):
    """Return the cheapest roster as a Solution.

    The inputs have the same form as in validate(): rows with the CSV column names,
    numbers as int, and need from staff_requirements().
    """
    if len(need) != HOURS_PER_WEEK:
        raise ValueError(f"expected need for {HOURS_PER_WEEK} hours, got {len(need)}")

    model = cp_model.CpModel()
    options_by = _create_options(model, staff, availability, shifts)
    for person in staff:
        _add_hard_rules(model, person, options_by[person["employee_id"]], settings)

    options = [option for own_options in options_by.values() for option in own_options]
    coverage, supervisors = _add_coverage_rules(model, options, need)
    min_hours = [
        _add_soft_rule(model, _total_hours(options_by[person["employee_id"]]), person["min_hours"])
        for person in staff
    ]

    # The objective ("min Z"): wages plus the three penalties.
    wages = sum(option.person["wage_cents"] * option.hours * option.chosen for option in options)
    short_price = settings.get("penalty_short_cents", 100_000)
    sup_price = settings.get("penalty_sup_cents", 30_000)
    min_hours_price = settings.get("penalty_min_hours_cents", 20_000)
    model.minimize(
        wages
        + short_price * sum(rule.missing for rule in coverage)
        + sup_price * sum(rule.missing for rule in supervisors)
        + min_hours_price * sum(rule.missing for rule in min_hours)
    )

    solver, status = _run_solver(model, settings.get("time_limit_sec", 30))
    return Solution(
        status=status,
        roster=[_roster_row(option) for option in options if solver.value(option.chosen)],
        wage_cents=solver.value(wages),
        short_penalty_cents=short_price * _count_missing(solver, coverage),
        sup_penalty_cents=sup_price * _count_missing(solver, supervisors),
        min_hours_penalty_cents=min_hours_price * _count_missing(solver, min_hours),
        solve_seconds=solver.wall_time,
    )


def _create_options(model, staff, availability, shifts):
    """C3: create a decision only for shifts that fit the person's availability.

    Returns {employee_id: [Option, ...]}. A shift without a decision can never be chosen.
    """
    windows = {(window["employee_id"], window["day"]): window for window in availability}
    options_by = {}
    for person in staff:
        employee_id = person["employee_id"]
        options_by[employee_id] = []
        for day in range(7):
            window = windows.get((employee_id, day))
            if window is None:
                continue  # no row means not available on this day
            for shift in shifts:
                start = shift["start_hour"]
                end = start + shift["length_hours"]
                if window["earliest_start"] <= start and end <= window["latest_end"]:
                    chosen = model.new_bool_var(f"{employee_id}_{day}_{shift['shift_id']}")
                    option = Option(person, day, shift, 24 * day + start, chosen)
                    options_by[employee_id].append(option)
    return options_by


def _add_hard_rules(model, person, options, settings):
    """C4, C5, C6 (maximum) and C7 for one person."""
    # C4: at most one shift per day.
    for day in range(7):
        model.add_at_most_one(option.chosen for option in options if option.day == day)

    # C5: two shifts that are too close together cannot both be chosen.
    min_rest = settings.get("min_rest_hours", 11)
    for index, first in enumerate(options):
        for second in options[:index]:
            if _too_close(first, second, min_rest):
                model.add_at_most_one(first.chosen, second.chosen)

    # C6: never more than max_hours.
    model.add(_total_hours(options) <= person["max_hours"])

    # C7: with one shift per day, the number of shifts is the number of working days.
    max_working_days = 7 - settings.get("min_days_off", 2)
    model.add(sum(option.chosen for option in options) <= max_working_days)


def _too_close(first, second, min_rest):
    """Return True if there is less than min_rest hours between two shifts.

    The week repeats, so either shift can come first: Sunday night is followed by
    Monday morning. The % sign (remainder) makes the clock start again after 168 hours.
    """
    first_to_second = (second.start - first.start) % HOURS_PER_WEEK
    second_to_first = (first.start - second.start) % HOURS_PER_WEEK
    return (
        first_to_second < first.hours + min_rest or second_to_first < second.hours + min_rest
    )


def _add_coverage_rules(model, options, need):
    """C1 (enough people) and C2 (a supervisor) for every hour that needs staff."""
    on_duty = [[] for _ in range(HOURS_PER_WEEK)]
    supervisors_on_duty = [[] for _ in range(HOURS_PER_WEEK)]
    for option in options:
        for hour in range(option.start, option.start + option.hours):
            slot = hour % HOURS_PER_WEEK  # Sunday night -> Monday
            on_duty[slot].append(option.chosen)
            if option.person["is_supervisor"] == 1:
                supervisors_on_duty[slot].append(option.chosen)

    open_slots = [slot for slot in range(HOURS_PER_WEEK) if need[slot] > 0]
    coverage = [_add_soft_rule(model, sum(on_duty[slot]), need[slot]) for slot in open_slots]
    supervisors = [_add_soft_rule(model, sum(supervisors_on_duty[slot]), 1) for slot in open_slots]
    return coverage, supervisors


def _add_soft_rule(model, amount, target):
    """Require amount + missing >= target. The objective makes missing expensive."""
    missing = model.new_int_var(0, target, "missing")
    model.add(amount + missing >= target)
    return SoftRule(amount, target, missing)


def _total_hours(options):
    return sum(option.hours * option.chosen for option in options)


def _run_solver(model, time_limit_sec):
    """Solve the model and return the solver and its status name."""
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_sec
    # Many rosters can have the same lowest cost. These three settings make the
    # solver pick the same one every time, unless the time limit stops it early.
    solver.parameters.random_seed = 0
    solver.parameters.num_workers = 8
    solver.parameters.interleave_search = True

    status = solver.solve(model)
    if status == cp_model.UNKNOWN:
        raise NoRosterError(
            f"{time_limit_sec} saniyede plan bulunamadı; settings.json dosyasındaki "
            "time_limit_sec değerini artırın veya daha az vardiya çeşidiyle deneyin."
        )
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        # An empty roster breaks no hard rule, and loader.py stops numbers that are too large
        # for the solver. So this means a bug.
        raise NoRosterError(
            "Bu veriyle plan hazırlanamadı. Sorun büyük olasılıkla dosyalarınızda değil, "
            f"programın kendisinde (solver durumu: {solver.status_name(status)})."
        )
    return solver, solver.status_name(status)


def _count_missing(solver, rules):
    """Count what is really missing in the chosen roster.

    If time runs out, the solver's own missing values can be higher than needed.
    """
    return sum(max(0, rule.target - solver.value(rule.amount)) for rule in rules)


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
