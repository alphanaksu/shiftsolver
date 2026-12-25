"""Count hour by hour how well a roster covers the week (docs/SPEC.md, section 8 items 2 and 3).

The result is plain rows and numbers, so the screen and the Excel export can use the same ones.
"""

from dataclasses import dataclass

from shiftsolver.requirements import HOURS_PER_WEEK


@dataclass
class Coverage:
    """The result of measure_coverage(). An open hour is an hour that needs staff."""

    hours: list  # 168 rows: t, need, scheduled, short, over and supervisors_on_duty
    employees: list  # one row per person: employee_id, hours, min_hours and max_hours

    @property
    def total_short(self):
        return sum(hour["short"] for hour in self.hours)

    @property
    def total_over(self):
        return sum(hour["over"] for hour in self.hours)

    @property
    def open_hours(self):
        return sum(hour["need"] > 0 for hour in self.hours)

    @property
    def covered_hours(self):
        """Open hours in which nobody is missing. A missing supervisor is not counted here."""
        return sum(hour["need"] > 0 and hour["short"] == 0 for hour in self.hours)

    @property
    def covered_percent(self):
        """How many of the open hours are covered, in percent (not rounded).

        None means that nobody is needed all week, so there is nothing to cover.
        """
        if self.open_hours == 0:
            return None
        return 100 * self.covered_hours / self.open_hours


def measure_coverage(roster, staff, need):
    """Compare the people on duty with the need in every hour and return a Coverage.

    roster: rows that passed validate(). staff and need have the same form as there.
    """
    if len(need) != HOURS_PER_WEEK:
        raise ValueError(f"expected need for {HOURS_PER_WEEK} hours, got {len(need)}")

    on_duty = [set() for _ in range(HOURS_PER_WEEK)]
    hours_by = {person["employee_id"]: 0 for person in staff}
    for shift in roster:
        hours_by[shift["employee_id"]] += shift["paid_hours"]
        midnight = 24 * shift["day"]
        for hour in range(midnight + shift["start"], midnight + shift["end"]):
            on_duty[hour % HOURS_PER_WEEK].add(shift["employee_id"])  # Sunday night -> Monday

    supervisors = {person["employee_id"] for person in staff if person["is_supervisor"] == 1}
    hours = [
        {
            "t": slot,
            "need": needed,
            "scheduled": len(people),
            "short": max(0, needed - len(people)),
            "over": max(0, len(people) - needed),
            "supervisors_on_duty": len(people & supervisors),
        }
        for slot, (needed, people) in enumerate(zip(need, on_duty))
    ]
    employees = [
        {
            "employee_id": person["employee_id"],
            "hours": hours_by[person["employee_id"]],
            "min_hours": person["min_hours"],
            "max_hours": person["max_hours"],
        }
        for person in staff
    ]
    return Coverage(hours, employees)
