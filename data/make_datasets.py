"""Write the three synthetic sample datasets (docs/SPEC.md, section 10).

Run from the project folder:  python data/make_datasets.py

Every number comes from the SPEC and nothing is random, so running this
again always gives exactly the same files.
"""

import csv
import json
from pathlib import Path

DATA_FOLDER = Path(__file__).parent

WEEKDAYS = range(0, 5)  # Monday to Friday
WEEKEND = range(5, 7)  # Saturday and Sunday
ALL_WEEK = range(0, 7)

DEMAND_COLUMNS = ["day", "hour", "volume"]
STAFF_COLUMNS = ["employee_id", "wage_cents", "min_hours", "max_hours", "is_supervisor"]
AVAILABILITY_COLUMNS = ["employee_id", "day", "earliest_start", "latest_end"]
SHIFT_COLUMNS = ["shift_id", "start_hour", "length_hours"]

# Settings that are the same in every dataset.
SHARED_SETTINGS = {
    "min_rest_hours": 11,
    "min_days_off": 2,
    "penalty_short_cents": 100000,
    "penalty_sup_cents": 30000,
    "penalty_min_hours_cents": 20000,
    "time_limit_sec": 30,
}


def hourly_volumes(blocks):
    """Turn (from_hour, to_hour, volume) blocks into 24 hourly volumes.

    Hours that are in no block stay 0. to_hour itself is not included.
    """
    volumes = [0] * 24
    for from_hour, to_hour, volume in blocks:
        for hour in range(from_hour, to_hour):
            volumes[hour] = volume
    return volumes


def demand_rows(week):
    """Turn 7 lists of 24 volumes into 168 (day, hour, volume) rows."""
    rows = []
    for day, volumes in enumerate(week):
        for hour, volume in enumerate(volumes):
            rows.append((day, hour, f"{volume:g}"))  # :g writes 39.0 as 39
    return rows


def window(employee_id, days, earliest_start, latest_end):
    """Return one availability row for each of the given days."""
    return [(employee_id, day, earliest_start, latest_end) for day in days]


def cafe_small():
    settings = {
        "mode": "cafe",
        "open_start": 7,
        "open_end": 19,
        "customers_per_staff_hour": 20,
        "min_staff_open": 2,
        **SHARED_SETTINGS,
    }

    weekday = hourly_volumes([(7, 9, 30), (9, 12, 35), (12, 14, 60), (14, 17, 30), (17, 19, 25)])
    weekend = hourly_volumes([(7, 10, 30), (10, 12, 55), (12, 15, 80), (15, 19, 40)])
    week = [weekday] * 5 + [weekend] * 2

    staff = [
        ("S01", 2000, 24, 40, 1),
        ("S02", 2000, 24, 40, 1),
        ("S03", 2000, 24, 40, 1),
        ("S04", 1500, 24, 40, 0),
        ("S05", 1500, 24, 40, 0),
        ("S06", 1300, 8, 20, 0),
        ("S07", 1350, 8, 20, 0),
        ("S08", 1400, 8, 20, 0),
    ]

    availability = []
    for person in staff:
        employee_id = person[0]
        if employee_id == "S06":  # a student: only afternoons on weekdays
            availability += window(employee_id, WEEKDAYS, 14, 19)
            availability += window(employee_id, WEEKEND, 7, 19)
        else:
            availability += window(employee_id, ALL_WEEK, 7, 19)

    shifts = [("M0715", 7, 8), ("L1119", 11, 8), ("M0712", 7, 5), ("L1419", 14, 5)]

    return settings, week, staff, availability, shifts


def cafe_stress():
    """Return cafe_small with 25% more customers and a smaller team."""
    settings, week, staff, availability, shifts = cafe_small()

    week = [[volume * 1.25 for volume in day] for day in week]

    removed = ("S03", "S08")
    staff = [person for person in staff if person[0] not in removed]
    availability = [
        row
        for row in availability
        if row[0] not in removed and not (row[0] == "S02" and row[1] in WEEKEND)
    ]

    return settings, week, staff, availability, shifts


def callcenter():
    settings = {
        "mode": "callcenter",
        "aht_sec": 300,
        "sl_target": 0.80,
        "sl_seconds": 20,
        "max_occupancy": 0.85,
        "shrinkage": 0.30,
        **SHARED_SETTINGS,
    }

    weekday = hourly_volumes([(0, 6, 10), (6, 9, 30), (9, 17, 60), (17, 22, 30), (22, 24, 10)])
    weekend = hourly_volumes([(0, 8, 10), (8, 20, 20), (20, 24, 10)])
    # Monday is the busy day: 30% more calls from 06:00 to 22:00.
    monday = [
        volume * 1.3 if 6 <= hour < 22 else volume for hour, volume in enumerate(weekday)
    ]
    week = [monday] + [weekday] * 4 + [weekend] * 2

    staff = []
    availability = []
    for number in range(1, 7):  # team leads
        employee_id = f"C{number:02d}"
        staff.append((employee_id, 2400, 32, 40, 1))
        availability += window(employee_id, ALL_WEEK, 0, 48)
    for number in range(1, 25):  # full-time agents
        employee_id = f"A{number:02d}"
        staff.append((employee_id, 1700, 32, 40, 0))
        availability += window(employee_id, ALL_WEEK, 0, 48)
    for number in range(25, 35):  # part-time agents: weekdays only from 16:00
        employee_id = f"A{number:02d}"
        staff.append((employee_id, 1600, 16, 24, 0))
        availability += window(employee_id, WEEKDAYS, 16, 48)
        availability += window(employee_id, WEEKEND, 0, 48)

    shifts = [
        ("M0614", 6, 8),
        ("L1422", 14, 8),
        ("N2206", 22, 8),
        ("D0917", 9, 8),
        ("D1018", 10, 8),
        ("P1014", 10, 4),
        ("P1721", 17, 4),
    ]

    return settings, week, staff, availability, shifts


def write_csv(path, columns, rows):
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)


def write_dataset(folder, dataset):
    """Write the five files of one dataset into folder."""
    settings, week, staff, availability, shifts = dataset
    folder.mkdir(parents=True, exist_ok=True)

    settings_text = json.dumps(settings, indent=2) + "\n"
    (folder / "settings.json").write_text(settings_text, encoding="utf-8")

    write_csv(folder / "demand.csv", DEMAND_COLUMNS, demand_rows(week))
    write_csv(folder / "staff.csv", STAFF_COLUMNS, staff)
    write_csv(folder / "availability.csv", AVAILABILITY_COLUMNS, availability)
    write_csv(folder / "shifts.csv", SHIFT_COLUMNS, shifts)


def main():
    write_dataset(DATA_FOLDER / "cafe_small", cafe_small())
    write_dataset(DATA_FOLDER / "callcenter", callcenter())
    write_dataset(DATA_FOLDER / "cafe_stress", cafe_stress())
    print("Wrote 3 datasets to", DATA_FOLDER)


if __name__ == "__main__":
    main()
