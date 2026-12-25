"""Read one dataset folder and check it before solving (docs/SPEC.md, section 3).

Problems stop the loading. They are collected first, so the user sees all of them
at once. Warnings do not stop it. Both are in plain Turkish, for people who do not
program; file, column and setting names stay exactly as they are in the files.
"""

import csv
import io
import json
import math
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from shiftsolver.requirements import HOURS_PER_WEEK, staff_requirements


class InputError(ValueError):
    """The dataset cannot be used. problems is a list with one sentence per problem."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__("\n- ".join([f"{len(problems)} sorun bulundu:", *problems]))


class NumberRule(NamedTuple):
    """Which numbers are allowed, in words (for the message) and as a check."""

    words: str
    allows: Callable
    whole: bool = False


def _whole(low, high):
    """Return the rule for a whole number from low to high."""
    words = f"en az {low}, en fazla {high} olan bir tam sayı"
    return NumberRule(words, lambda number: low <= number <= high, whole=True)


def _between(low, high):
    """Return the rule for a number from low to high. Decimals are fine."""
    words = f"en az {low}, en fazla {high} olan bir sayı"
    return NumberRule(words, lambda number: low <= number <= high)


def _above_zero(high):
    """Return the rule for a number that may be almost 0, but not 0."""
    words = f"0'dan büyük ve en fazla {high} olan bir sayı"
    return NumberRule(words, lambda number: 0 < number <= high)


TEXT = None  # no number rule: any text is fine, but it cannot be empty
BELOW_ONE = NumberRule("en az 0 olan ve 1'den küçük bir sayı", lambda number: 0 <= number < 1)
YES_NO = NumberRule("1 (evet) veya 0 (hayır)", lambda number: number in (0, 1), whole=True)
PENALTY = _whole(0, 10_000_000)

# The upper limits are generous for a real cafe or call center. They only stop absurd numbers,
# which could crash the program or keep it busy forever (SPEC section 3.6).
MAX_CALLS_AT_ONCE = 500  # in the busiest hour, on average

# The columns of each CSV file (SPEC sections 3.2 to 3.5).
COLUMNS = {
    "demand.csv": {"day": _whole(0, 6), "hour": _whole(0, 23), "volume": _between(0, 10_000)},
    "staff.csv": {
        "employee_id": TEXT,
        "wage_cents": _whole(1, 100_000),
        "min_hours": _whole(0, HOURS_PER_WEEK),
        "max_hours": _whole(0, HOURS_PER_WEEK),
        "is_supervisor": YES_NO,
    },
    "availability.csv": {
        "employee_id": TEXT,
        "day": _whole(0, 6),
        "earliest_start": _whole(0, 23),
        "latest_end": _whole(1, 48),
    },
    "shifts.csv": {
        "shift_id": TEXT,
        "start_hour": _whole(0, 23),
        "length_hours": _whole(1, 12),
    },
}

# Two rows of a file may not have the same values in these columns.
UNIQUE = {
    "demand.csv": ("day", "hour"),
    "staff.csv": ("employee_id",),
    "availability.csv": ("employee_id", "day"),
    "shifts.csv": ("shift_id",),
}

# Every setting with its default and its rule (SPEC section 3.1).
SETTINGS_FOR_BOTH = {
    # The week repeats, so a 12-hour shift can never have more than 156 hours of rest.
    "min_rest_hours": (11, _whole(0, HOURS_PER_WEEK - 12)),
    "min_days_off": (2, _whole(0, 7)),
    "penalty_short_cents": (100_000, PENALTY),
    "penalty_sup_cents": (30_000, PENALTY),
    "penalty_min_hours_cents": (20_000, PENALTY),
    "time_limit_sec": (30, _above_zero(3600)),
}
SETTINGS_BY_MODE = {
    "cafe": {
        "open_start": (0, _whole(0, 23)),
        "open_end": (24, _whole(1, 24)),
        "customers_per_staff_hour": (20, _between(0.1, 1000)),
        "min_staff_open": (2, _whole(0, 100)),
    },
    "callcenter": {
        "aht_sec": (300, _above_zero(3600)),
        "sl_target": (0.80, BELOW_ONE),
        "sl_seconds": (20, _between(0, 3600)),
        "max_occupancy": (0.85, _between(0.1, 1)),
        "shrinkage": (0.30, _between(0, 0.9)),
    },
}


def load(folder):
    """Read and check one dataset folder, for example data/cafe_small.

    Returns (inputs, warnings). inputs fits solve(**inputs) and validate(roster, **inputs);
    warnings is a list of sentences. Raises InputError if the data cannot be used.
    """
    folder = Path(folder)
    if not folder.is_dir():
        raise InputError([f"klasör bulunamadı: {folder}"])

    problems = []
    warnings = []
    settings = _read_settings(folder, problems, warnings)
    demand = _read_table(folder, "demand.csv", problems)
    _check_demand(demand, settings, problems)
    staff = _read_table(folder, "staff.csv", problems)
    _check_staff(staff, problems)
    availability = _read_table(folder, "availability.csv", problems)
    _check_availability(availability, staff, problems)
    shifts = _read_table(folder, "shifts.csv", problems)
    if problems:
        raise InputError(problems)

    # The rows of demand.csv can be in any order, but need starts at Monday 00:00.
    in_order = sorted(demand.values(), key=lambda row: (row["day"], row["hour"]))
    inputs = {
        "staff": list(staff.values()),
        "availability": list(availability.values()),
        "shifts": list(shifts.values()),
        "settings": settings,
        "need": staff_requirements([row["volume"] for row in in_order], settings),
    }
    return inputs, warnings + _staffing_warnings(inputs["staff"], inputs["need"])


# --- Reading the files ---
#
# A value that breaks its rule is reported and becomes None. A file that cannot be used
# at all also becomes None. Later checks skip None, so a broken value is reported once.


def _read_text(folder, file_name, problems):
    """Return the contents of a file, or None if it cannot be read."""
    try:
        # Excel can put an invisible mark at the start of a file; "utf-8-sig" removes it.
        return (folder / file_name).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        problems.append(f"{file_name}: dosya bulunamadı")
    except OSError:
        problems.append(f"{file_name}: dosya açılamıyor; dosyayı ve okuma iznini kontrol edin")
    except UnicodeDecodeError:
        problems.append(
            f"{file_name}: UTF-8 metin dosyası değil; "
            "Excel'de \"CSV UTF-8\" olarak kaydedin"
        )
    return None


def _read_settings(folder, problems, warnings):
    """Return settings.json with the defaults filled in, or None if it cannot be used."""
    text = _read_text(folder, "settings.json", problems)
    if text is None:
        return None
    try:
        # Without _to_number, a whole number with more than 4300 digits would be a Python error.
        given = json.loads(text, parse_int=_to_number)
    except json.JSONDecodeError as error:
        problems.append(
            f"settings.json, satır {error.lineno}: yazım hatası var; bu satırda veya bir "
            "üst satırda eksik virgül ya da tırnak olabilir"
        )
        return None
    if not isinstance(given, dict):
        problems.append('settings.json: { } içinde "ad": değer çiftleri olmalı')
        return None

    mode = given.get("mode")
    if mode not in ("cafe", "callcenter"):
        found = f"mode için yazılan {mode!r} geçersiz" if "mode" in given else "mode eksik"
        problems.append(f'settings.json: {found}; "cafe" veya "callcenter" olmalı')
        return None

    known = {"mode", *SETTINGS_FOR_BOTH}.union(*SETTINGS_BY_MODE.values())
    for name in given:
        if name not in known:
            warnings.append(
                f"settings.json: {name!r} adında bir ayar yok, dikkate alınmadı; "
                "yazımını kontrol edin"
            )

    settings = {"mode": mode}
    for name, (default, rule) in (SETTINGS_BY_MODE[mode] | SETTINGS_FOR_BOTH).items():
        value = given.get(name, default)
        settings[name] = _follow_rule(value, rule)
        if settings[name] is None:
            problems.append(f"settings.json: {_describe_wrong_value(name, value, rule)}")

    if mode == "cafe" and None not in (settings["open_start"], settings["open_end"]):
        if settings["open_start"] >= settings["open_end"]:
            problems.append(
                f"settings.json: open_end ({settings['open_end']}), open_start "
                f"({settings['open_start']}) değerinden büyük olmalı; gece yarısından sonra "
                "kapanış desteklenmiyor"
            )
            settings["open_start"] = settings["open_end"] = None
    return settings


def _read_table(folder, file_name, problems):
    """Return {row number: row} for one CSV file, or None if it cannot be used.

    Row numbers are the ones Excel shows: the header is row 1.
    """
    text = _read_text(folder, file_name, problems)
    if text is None:
        return None
    try:
        lines = list(csv.reader(io.StringIO(text), strict=True))
    except csv.Error:
        problems.append(f"{file_name}: CSV olarak okunamıyor; fazla veya eksik tırnak olabilir")
        return None

    cells_by_row = {
        number: [cell.strip() for cell in cells]
        for number, cells in enumerate(lines, start=1)
        if any(cell.strip() for cell in cells)  # skip empty rows
    }
    if not cells_by_row:
        problems.append(f"{file_name}: dosya boş")
        return None
    header = cells_by_row.pop(min(cells_by_row))
    while not header[-1]:
        header.pop()  # Excel sometimes adds columns without a name at the end
    if problem := _describe_header_problem(header, COLUMNS[file_name]):
        problems.append(f"{file_name}: {problem}")
        return None
    if not cells_by_row:
        problems.append(f"{file_name}: başlığın altında hiç satır yok")
        return None

    rows = {}
    for number, cells in cells_by_row.items():
        rows[number], row_problems = _read_row(header, cells, COLUMNS[file_name])
        problems += [f"{file_name}, satır {number}: {problem}" for problem in row_problems]
    _check_unique(file_name, rows, problems)
    return rows


def _describe_header_problem(header, columns):
    """Say what is wrong with the column names ("" if nothing). Extra columns are fine."""
    missing = [column for column in columns if column not in header]
    if missing and ";" in "".join(header):
        return "sütunlar noktalı virgülle (;) ayrılmış, virgülle (,) ayrılmalı"
    if missing:
        return f"eksik sütun: {', '.join(missing)}; dosyadaki sütunlar: {', '.join(header)}"
    repeated = [column for column in columns if header.count(column) > 1]
    if repeated:
        return f"birden fazla kez yazılmış sütun: {', '.join(repeated)}"
    return ""


def _read_row(header, cells, columns):
    """Return one row with its numbers as numbers, and a list of its problems."""
    if any(cells[len(header) :]):
        # 37,5 would become the two values 37 and 5, so nothing in this row can be trusted.
        problem = "sütun sayısından fazla değer var; ondalık sayıları noktayla yazın, örneğin 37.5"
        return dict.fromkeys(columns), [problem]

    texts = dict.fromkeys(header, "") | dict(zip(header, cells))
    row = {}
    problems = []
    for column, rule in columns.items():
        text = texts[column]
        if not text:
            row[column] = None
            problems.append(f"{column} boş")
        elif rule is TEXT:
            row[column] = text
        else:
            row[column] = _follow_rule(_to_number(text), rule)
            if row[column] is None:
                problems.append(_describe_wrong_value(column, text, rule))
    return row, problems


def _describe_wrong_value(name, value, rule):
    return f"{name} için yazılan {value!r} geçersiz; {rule.words} olmalı"


def _to_number(text):
    """Turn "7" into 7 and "37.5" into 37.5. Anything else stays text."""
    for number_type in (int, float):
        try:
            return number_type(text)
        except ValueError:
            pass
    return text


def _follow_rule(value, rule):
    """Return value if it is a number that follows the rule, otherwise None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None  # Python counts True as the number 1, so true/false is refused here
    if not abs(value) <= sys.float_info.max:
        return None  # "nan", "inf" and numbers with hundreds of digits
    if rule.whole and value != int(value):
        return None
    if not rule.allows(value):
        return None
    return int(value) if rule.whole else value


# --- Checks that compare several values, rows or files ---


def _check_unique(file_name, rows, problems):
    """No two rows may describe the same thing, for example the same hour."""
    first_row = {}
    for number, row in rows.items():
        key = tuple(row[column] for column in UNIQUE[file_name])
        if None in key:
            continue
        if key in first_row:
            described = ", ".join(f"{column} {row[column]}" for column in UNIQUE[file_name])
            problems.append(
                f"{file_name}, satır {number}: {described} zaten {first_row[key]}. satırda var"
            )
        else:
            first_row[key] = number


def _check_demand(demand, settings, problems):
    """Every hour of the week needs a row, and a closed cafe has no customers."""
    if demand is None:
        return

    found = {(row["day"], row["hour"]) for row in demand.values()}
    missing = [divmod(slot, 24) for slot in range(HOURS_PER_WEEK) if divmod(slot, 24) not in found]
    all_readable = not any(None in day_hour for day_hour in found)
    if missing and all_readable:
        day, hour = missing[0]
        problems.append(
            f"demand.csv: haftanın {HOURS_PER_WEEK} saatinden {len(missing)} tanesinin satırı "
            f"yok; ilk eksik: day {day}, hour {hour}"
        )

    if settings is None:
        return
    if settings["mode"] == "callcenter":
        _check_busiest_hour(demand, settings["aht_sec"], problems)
        return
    opens, closes = settings["open_start"], settings["open_end"]
    if None in (opens, closes):
        return
    for number, row in demand.items():
        hour, customers = row["hour"], row["volume"]
        if None not in (hour, customers) and customers > 0 and not opens <= hour < closes:
            problems.append(
                f"demand.csv, satır {number}: hour {hour} için {customers} müşteri yazılmış, "
                f"ama kafe yalnızca {opens} ile {closes} saatleri arasında açık"
            )


def _check_busiest_hour(demand, aht_sec, problems):
    """Calls and aht_sec can both be fine on their own, but far too much together.

    Erlang C counts up one agent at a time, so its time grows with calls x aht_sec.
    """
    if aht_sec is None:
        return
    # A broken volume is None and already reported, so it counts as 0 here.
    calls = {number: row["volume"] or 0 for number, row in demand.items()}
    busiest = max(calls, key=calls.get)
    if calls[busiest] * aht_sec / 3600 > MAX_CALLS_AT_ONCE:
        most_calls = math.floor(MAX_CALLS_AT_ONCE * 3600 / aht_sec)
        problems.append(
            f"demand.csv, satır {busiest}: en yoğun saat için {calls[busiest]} çağrı yazılmış, "
            f"ama aht_sec {aht_sec} iken bir saatte en fazla {most_calls} çağrı olabilir"
        )


def _check_staff(staff, problems):
    """Nobody can have a minimum above their maximum."""
    for number, row in (staff or {}).items():
        if None in (row["min_hours"], row["max_hours"]):
            continue
        if row["min_hours"] > row["max_hours"]:
            problems.append(
                f"staff.csv, satır {number}: min_hours ({row['min_hours']}), max_hours "
                f"({row['max_hours']}) değerinden büyük olamaz"
            )


def _check_availability(availability, staff, problems):
    """Every person must exist, and every window must end after it starts."""
    known_ids = {row["employee_id"] for row in (staff or {}).values()}
    all_ids_readable = staff is not None and None not in known_ids

    for number, row in (availability or {}).items():
        employee_id, start, end = row["employee_id"], row["earliest_start"], row["latest_end"]
        if employee_id and all_ids_readable and employee_id not in known_ids:
            problems.append(
                f"availability.csv, satır {number}: employee_id {employee_id}, staff.csv "
                "dosyasında yok"
            )
        if None not in (start, end) and end <= start:
            problems.append(
                f"availability.csv, satır {number}: latest_end ({end}), earliest_start "
                f"({start}) değerinden büyük olmalı; ertesi gün saat {end:02}:00 için "
                f"{end + 24} yazın"
            )


def _staffing_warnings(staff, need):
    """Describe what will go wrong in the roster even though the data is valid."""
    warnings = []
    capacity = sum(person["max_hours"] for person in staff)
    if capacity < sum(need):
        warnings.append(
            f"staff.csv: herkes birlikte en fazla {capacity} saat çalışabilir, ama "
            f"{sum(need)} saat gerekiyor; bazı saatlerde personel eksik kalacak"
        )
    if not any(person["is_supervisor"] for person in staff):
        warnings.append(
            "staff.csv: is_supervisor sütununda hiç 1 yok; hiçbir saatte sorumlu bulunmayacak"
        )
    return warnings
