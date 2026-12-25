"""Tests for shiftsolver/loader.py. The rules come from docs/SPEC.md, section 3."""

import json
import time

import pytest

from shiftsolver.loader import InputError, load
from shiftsolver.model import solve
from shiftsolver.requirements import staff_requirements
from shiftsolver.validate import validate
from test_datasets import DATA_FOLDER, DATASETS, read_rows, read_settings

# A tiny cafe without any problem: open 08:00-10:00, 10 customers in every open hour.
# In demand.csv, day d and hour h are in row 24 * d + h + 2 (row 1 is the header).
GOOD_FILES = {
    "settings.json": '{\n"mode": "cafe",\n"open_start": 8,\n"open_end": 10\n}\n',
    "demand.csv": "day,hour,volume\n"
    + "".join(
        f"{day},{hour},{10 if hour in (8, 9) else 0}\n" for day in range(7) for hour in range(24)
    ),
    "staff.csv": "employee_id,wage_cents,min_hours,max_hours,is_supervisor\n"
    "S01,2000,8,40,1\n"
    "S02,1500,0,40,0\n",
    "availability.csv": "employee_id,day,earliest_start,latest_end\n"
    "S01,0,8,16\n"
    "S01,1,22,30\n"
    "S02,0,0,48\n",
    "shifts.csv": "shift_id,start_hour,length_hours\nDAY,8,8\nNIGHT,22,8\n",
}
CALLCENTER = '{"mode": "callcenter"}'


@pytest.fixture
def write_dataset(tmp_path):
    """Return a function that writes the good files, with some of them replaced."""

    def write(replacements=None):
        for file_name, text in (GOOD_FILES | (replacements or {})).items():
            (tmp_path / file_name).write_text(text, encoding="utf-8")
        return tmp_path

    return write


def edited(file_name, old, new):
    """Return the text of a good file with one piece of it changed."""
    assert GOOD_FILES[file_name].count(old) == 1, f"{old!r} must appear exactly once"
    return GOOD_FILES[file_name].replace(old, new)


def problems_in(folder):
    with pytest.raises(InputError) as caught:
        load(folder)
    return caught.value.problems


# --- Good data ---


@pytest.mark.parametrize("dataset", DATASETS)
def test_sample_dataset_loads_completely(dataset):
    inputs, _ = load(DATA_FOLDER / dataset)

    assert inputs["settings"] == read_settings(dataset)
    volumes = [float(row["volume"]) for row in read_rows(dataset, "demand")]
    assert inputs["need"] == staff_requirements(volumes, read_settings(dataset))
    for table in ("staff", "availability", "shifts"):
        as_text = [{name: str(value) for name, value in row.items()} for row in inputs[table]]
        assert as_text == read_rows(dataset, table)


def test_only_the_stress_cafe_gives_a_warning():
    warnings = {dataset: load(DATA_FOLDER / dataset)[1] for dataset in DATASETS}
    assert warnings == {
        "cafe_small": [],
        "callcenter": [],
        "cafe_stress": [
            "staff.csv: herkes birlikte en fazla 200 saat çalışabilir, ama 237 saat gerekiyor; "
            "bazı saatlerde personel eksik kalacak"
        ],
    }


def test_numbers_are_numbers_and_ids_are_text(write_dataset):
    inputs, warnings = load(write_dataset())
    assert warnings == []
    assert inputs["staff"][0] == {
        "employee_id": "S01",
        "wage_cents": 2000,
        "min_hours": 8,
        "max_hours": 40,
        "is_supervisor": 1,
    }
    assert inputs["need"] == [2 if slot % 24 in (8, 9) else 0 for slot in range(168)]


def test_cafe_defaults(write_dataset):
    folder = write_dataset({"settings.json": '{"mode": "cafe"}'})
    assert load(folder)[0]["settings"] == {
        "mode": "cafe",
        "open_start": 0,
        "open_end": 24,
        "customers_per_staff_hour": 20,
        "min_staff_open": 2,
        "min_rest_hours": 11,
        "min_days_off": 2,
        "penalty_short_cents": 100_000,
        "penalty_sup_cents": 30_000,
        "penalty_min_hours_cents": 20_000,
        "time_limit_sec": 30,
    }


def test_callcenter_defaults(write_dataset):
    settings = load(write_dataset({"settings.json": CALLCENTER}))[0]["settings"]
    assert settings == {
        "mode": "callcenter",
        "aht_sec": 300,
        "sl_target": 0.80,
        "sl_seconds": 20,
        "max_occupancy": 0.85,
        "shrinkage": 0.30,
        "min_rest_hours": 11,
        "min_days_off": 2,
        "penalty_short_cents": 100_000,
        "penalty_sup_cents": 30_000,
        "penalty_min_hours_cents": 20_000,
        "time_limit_sec": 30,
    }


def test_demand_rows_can_be_in_any_order(write_dataset):
    header, *rows = edited("demand.csv", "\n3,8,10\n", "\n3,8,90\n").splitlines()
    folder = write_dataset({"demand.csv": "\n".join([header, *reversed(rows)])})
    need = load(folder)[0]["need"]
    assert need[24 * 3 + 8] == 5
    assert sum(need) == 13 * 2 + 5


def test_harmless_differences_are_accepted(write_dataset):
    # An invisible mark at the start (Excel), an extra column, spaces, empty rows.
    staff = (
        "\ufeffemployee_id,notes,wage_cents,min_hours,max_hours,is_supervisor,\n"
        " S01 ,early bird, 2000,8,40,1,\n"
        ",,,,,,\n"
        "\n"
        "S02,,1500,0,40,0,\n"
    )
    inputs, warnings = load(write_dataset({"staff.csv": staff}))
    assert warnings == []
    assert inputs["staff"] == load(write_dataset())[0]["staff"]


def test_whole_number_written_as_a_decimal_becomes_a_whole_number(write_dataset):
    folder = write_dataset({"shifts.csv": edited("shifts.csv", "DAY,8,8", "DAY,8,8.0")})
    assert str(load(folder)[0]["shifts"][0]["length_hours"]) == "8"


# --- Warnings ---


def test_warning_without_a_supervisor(write_dataset):
    folder = write_dataset({"staff.csv": edited("staff.csv", "8,40,1", "8,40,0")})
    assert load(folder)[1] == [
        "staff.csv: is_supervisor sütununda hiç 1 yok; hiçbir saatte sorumlu bulunmayacak"
    ]


@pytest.mark.parametrize("second_person_hours, warns", [(19, True), (20, False)])
def test_warning_when_capacity_is_below_need(write_dataset, second_person_hours, warns):
    # The cafe needs 7 days x 2 hours x 2 people = 28 hours. The first person can work 8.
    staff = edited("staff.csv", "8,40,1", "8,8,1").replace("0,40,0", f"0,{second_person_hours},0")
    assert bool(load(write_dataset({"staff.csv": staff}))[1]) == warns


def test_warning_for_a_misspelled_setting(write_dataset):
    settings = edited("settings.json", '"open_end": 10', '"open_end": 10,\n"min_rest_hour": 9')
    inputs, warnings = load(write_dataset({"settings.json": settings}))
    assert warnings == [
        "settings.json: 'min_rest_hour' adında bir ayar yok, dikkate alınmadı; "
        "yazımını kontrol edin"
    ]
    assert inputs["settings"]["min_rest_hours"] == 11


# --- One small broken example per check ---


@pytest.mark.parametrize(
    "file_name, old, new, problem",
    [
        # demand.csv
        (
            "demand.csv", "\n6,23,0", "",
            "demand.csv: haftanın 168 saatinden 1 tanesinin satırı yok; ilk eksik: day 6, hour 23",
        ),
        (
            "demand.csv", "\n6,23,0", "\n6,23,0\n6,23,0",
            "demand.csv, satır 170: day 6, hour 23 zaten 169. satırda var",
        ),
        (
            "demand.csv", "\n0,3,0", "\n0,3,5",
            "demand.csv, satır 5: hour 3 için 5 müşteri yazılmış, ama kafe yalnızca 8 ile 10 "
            "saatleri arasında açık",
        ),
        (
            "demand.csv", "\n0,10,0", "\n0,10,4",
            "demand.csv, satır 12: hour 10 için 4 müşteri yazılmış, ama kafe yalnızca 8 ile 10 "
            "saatleri arasında açık",
        ),
        (
            "demand.csv", "\n6,23,0", "\n7,23,0",
            "demand.csv, satır 169: day için yazılan '7' geçersiz; en az 0, en fazla 6 olan bir "
            "tam sayı olmalı",
        ),
        (
            "demand.csv", "\n6,23,0", "\n6,24,0",
            "demand.csv, satır 169: hour için yazılan '24' geçersiz; en az 0, en fazla 23 olan "
            "bir tam sayı olmalı",
        ),
        (
            "demand.csv", "\n0,8,10", "\n0,8,-1",
            "demand.csv, satır 10: volume için yazılan '-1' geçersiz; en az 0, en fazla 10000 "
            "olan bir sayı olmalı",
        ),
        (
            "demand.csv", "\n0,8,10", "\n0,8,ten",
            "demand.csv, satır 10: volume için yazılan 'ten' geçersiz; en az 0, en fazla 10000 "
            "olan bir sayı olmalı",
        ),
        (
            "demand.csv", "\n0,8,10", "\n0,8,nan",
            "demand.csv, satır 10: volume için yazılan 'nan' geçersiz; en az 0, en fazla 10000 "
            "olan bir sayı olmalı",
        ),
        (
            "demand.csv", "\n0,8,10", "\n0,8,inf",
            "demand.csv, satır 10: volume için yazılan 'inf' geçersiz; en az 0, en fazla 10000 "
            "olan bir sayı olmalı",
        ),
        (
            "demand.csv", "\n0,8,10", "\n0,8,",
            "demand.csv, satır 10: volume boş",
        ),
        (
            "demand.csv", "\n0,8,10", "\n0,8,37,5",
            "demand.csv, satır 10: sütun sayısından fazla değer var; ondalık sayıları noktayla "
            "yazın, örneğin 37.5",
        ),
        # staff.csv
        (
            "staff.csv", "S02,1500", ",1500",
            "staff.csv, satır 3: employee_id boş",
        ),
        (
            "staff.csv", "S02,1500", "S02,0",
            "staff.csv, satır 3: wage_cents için yazılan '0' geçersiz; en az 1, en fazla 100000 "
            "olan bir tam sayı olmalı",
        ),
        (
            "staff.csv", "S02,1500", "S02,15.5",
            "staff.csv, satır 3: wage_cents için yazılan '15.5' geçersiz; en az 1, en fazla 100000 "
            "olan bir tam sayı olmalı",
        ),
        (
            "staff.csv", "S02,1500", "S02,abc",
            "staff.csv, satır 3: wage_cents için yazılan 'abc' geçersiz; en az 1, en fazla 100000 "
            "olan bir tam sayı olmalı",
        ),
        (
            "staff.csv", "8,40,1", "-8,40,1",
            "staff.csv, satır 2: min_hours için yazılan '-8' geçersiz; en az 0, en fazla 168 olan "
            "bir tam sayı olmalı",
        ),
        (
            "staff.csv", "8,40,1", "8,many,1",
            "staff.csv, satır 2: max_hours için yazılan 'many' geçersiz; en az 0, en fazla 168 "
            "olan bir tam sayı olmalı",
        ),
        (
            "staff.csv", "8,40,1", "41,40,1",
            "staff.csv, satır 2: min_hours (41), max_hours (40) değerinden büyük olamaz",
        ),
        (
            "staff.csv", "8,40,1", "8,40,2",
            "staff.csv, satır 2: is_supervisor için yazılan '2' geçersiz; 1 (evet) veya 0 (hayır) "
            "olmalı",
        ),
        (
            "staff.csv", "S02,1500,0,40,0\n", "S02,1500,0,40,0\nS02,1600,0,40,0\n",
            "staff.csv, satır 4: employee_id S02 zaten 3. satırda var",
        ),
        # availability.csv
        (
            "availability.csv", "S02,0", "S99,0",
            "availability.csv, satır 4: employee_id S99, staff.csv dosyasında yok",
        ),
        (
            "availability.csv", "S02,0", "S02,7",
            "availability.csv, satır 4: day için yazılan '7' geçersiz; en az 0, en fazla 6 olan "
            "bir tam sayı olmalı",
        ),
        (
            "availability.csv", "S02,0,0,48", "S02,0,24,48",
            "availability.csv, satır 4: earliest_start için yazılan '24' geçersiz; en az 0, en "
            "fazla 23 olan bir tam sayı olmalı",
        ),
        (
            "availability.csv", "S02,0,0,48", "S02,0,0,49",
            "availability.csv, satır 4: latest_end için yazılan '49' geçersiz; en az 1, en fazla "
            "48 olan bir tam sayı olmalı",
        ),
        (
            "availability.csv", "S02,0,0,48", "S02,0,0,0",
            "availability.csv, satır 4: latest_end için yazılan '0' geçersiz; en az 1, en fazla "
            "48 olan bir tam sayı olmalı",
        ),
        (
            "availability.csv", "1,22,30", "1,22,6",
            "availability.csv, satır 3: latest_end (6), earliest_start (22) değerinden büyük "
            "olmalı; ertesi gün saat 06:00 için 30 yazın",
        ),
        (
            "availability.csv", "1,22,30", "1,22,22",
            "availability.csv, satır 3: latest_end (22), earliest_start (22) değerinden büyük "
            "olmalı; ertesi gün saat 22:00 için 46 yazın",
        ),
        (
            "availability.csv", "S01,1,22,30", "S01,0,18,22",
            "availability.csv, satır 3: employee_id S01, day 0 zaten 2. satırda var",
        ),
        # shifts.csv
        (
            "shifts.csv", "NIGHT,22,8", "NIGHT,22,13",
            "shifts.csv, satır 3: length_hours için yazılan '13' geçersiz; en az 1, en fazla 12 "
            "olan bir tam sayı olmalı",
        ),
        (
            "shifts.csv", "NIGHT,22,8", "NIGHT,22,0",
            "shifts.csv, satır 3: length_hours için yazılan '0' geçersiz; en az 1, en fazla 12 "
            "olan bir tam sayı olmalı",
        ),
        (
            "shifts.csv", "NIGHT,22,8", "NIGHT,24,8",
            "shifts.csv, satır 3: start_hour için yazılan '24' geçersiz; en az 0, en fazla 23 "
            "olan bir tam sayı olmalı",
        ),
        (
            "shifts.csv", "NIGHT,22,8", ",22,8",
            "shifts.csv, satır 3: shift_id boş",
        ),
        (
            "shifts.csv", "NIGHT,22,8", "DAY,22,8",
            "shifts.csv, satır 3: shift_id DAY zaten 2. satırda var",
        ),
        # The header, or the file as a whole
        (
            "shifts.csv", "length_hours", "length",
            "shifts.csv: eksik sütun: length_hours; dosyadaki sütunlar: shift_id, start_hour, "
            "length",
        ),
        (
            "shifts.csv", "shift_id,", "shift_id,start_hour,",
            "shifts.csv: birden fazla kez yazılmış sütun: start_hour",
        ),
        (
            "shifts.csv", "NIGHT,22,8", '"NIGHT,22,8',
            "shifts.csv: CSV olarak okunamıyor; fazla veya eksik tırnak olabilir",
        ),
        # settings.json
        (
            "settings.json", '"cafe"', '"bar"',
            "settings.json: mode için yazılan 'bar' geçersiz; \"cafe\" veya \"callcenter\" "
            "olmalı",
        ),
        (
            "settings.json", '"mode": "cafe",\n', "",
            'settings.json: mode eksik; "cafe" veya "callcenter" olmalı',
        ),
        (
            "settings.json", '"open_end": 10', '"open_end": 8',
            "settings.json: open_end (8), open_start (8) değerinden büyük olmalı; gece yarısından "
            "sonra kapanış desteklenmiyor",
        ),
        (
            "settings.json", '"open_end": 10', '"open_end": "10"',
            "settings.json: open_end için yazılan '10' geçersiz; en az 1, en fazla 24 olan bir "
            "tam sayı olmalı",
        ),
        (
            "settings.json", '"open_end": 10', '"open_end": 10,\n"time_limit_sec": 3601',
            "settings.json: time_limit_sec için yazılan 3601 geçersiz; 0'dan büyük ve en fazla "
            "3600 olan bir sayı olmalı",
        ),
        (
            "settings.json", '"open_start": 8,', '"open_start": 8',
            "settings.json, satır 4: yazım hatası var; bu satırda veya bir üst satırda eksik "
            "virgül ya da tırnak olabilir",
        ),
    ],
)
def test_broken_data_gives_exactly_one_clear_message(write_dataset, file_name, old, new, problem):
    folder = write_dataset({file_name: edited(file_name, old, new)})
    assert problems_in(folder) == [problem]


@pytest.mark.parametrize(
    "mode, name, refused, accepted",
    [
        ("cafe", "open_start", [-1, 24, 7.5], [0]),
        ("cafe", "open_end", [0, 25], [24]),
        ("cafe", "customers_per_staff_hour", [0, 0.09, 1000.1, None, True], [0.1, 1000]),
        ("cafe", "min_staff_open", [-1, 1.5, 101], [0, 100]),
        ("callcenter", "aht_sec", [0, 3600.1, "fast"], [0.5, 3600]),
        ("callcenter", "sl_target", [-0.1, 1], [0, 0.99]),
        ("callcenter", "sl_seconds", [-1, 3600.1], [0, 3600]),
        ("callcenter", "max_occupancy", [0, 0.09, 1.1], [0.1, 1]),
        ("callcenter", "shrinkage", [-0.1, 0.91, 1], [0, 0.9]),
        ("cafe", "min_rest_hours", [-1, 157], [0, 156]),
        ("cafe", "min_days_off", [-1, 8], [0, 7]),
        ("cafe", "penalty_short_cents", [-1, 0.5, 10_000_001], [0, 10_000_000]),
        ("cafe", "penalty_sup_cents", [-1, 0.5, 10_000_001], [0, 10_000_000]),
        ("cafe", "penalty_min_hours_cents", [-1, 0.5, 10_000_001], [0, 10_000_000]),
        ("cafe", "time_limit_sec", [0, 3600.1, float("nan"), float("inf")], [0.5, 3600]),
    ],
)
def test_limits_of_every_setting(write_dataset, mode, name, refused, accepted):
    for value in refused:
        folder = write_dataset({"settings.json": json.dumps({"mode": mode, name: value})})
        [problem] = problems_in(folder)
        assert problem.startswith(f"settings.json: {name} için yazılan {value!r} geçersiz; ")
    for value in accepted:
        folder = write_dataset({"settings.json": json.dumps({"mode": mode, name: value})})
        assert load(folder)[0]["settings"][name] == value


# --- Numbers that are too large ---


@pytest.mark.parametrize(
    "column, file_name, old, new, highest, too_high",
    [
        ("volume", "demand.csv", "\n0,8,10", "\n0,8,{}", "10000", "10000.1"),
        ("wage_cents", "staff.csv", "S02,1500", "S02,{}", "100000", "100001"),
        ("min_hours", "staff.csv", "0,40,0", "{},168,0", "168", "169"),
        ("max_hours", "staff.csv", "0,40,0", "0,{},0", "168", "169"),
    ],
)
def test_upper_limit_of_every_column(
    write_dataset, column, file_name, old, new, highest, too_high
):
    load(write_dataset({file_name: edited(file_name, old, new.format(highest))}))
    folder = write_dataset({file_name: edited(file_name, old, new.format(too_high))})
    [problem] = problems_in(folder)
    assert f"{column} için yazılan '{too_high}' geçersiz; en az " in problem
    assert f", en fazla {highest} olan " in problem


def busy_call_center(calls, aht_sec):
    """Return the files of a call center with this many calls on Monday at 09:00 (row 11)."""
    return {
        "settings.json": json.dumps({"mode": "callcenter", "aht_sec": aht_sec}),
        "demand.csv": edited("demand.csv", "\n0,9,10", f"\n0,9,{calls}"),
    }


# At most 500 calls at once: 6000 calls of 300 seconds are 6000 x 300 / 3600 = 500.
@pytest.mark.parametrize(
    "aht_sec, accepted, refused, most_calls",
    [(300, 6000, 6000.1, 6000), (3600, 500, 501, 500), (420, 4285.7, 4285.8, 4285)],
)
def test_busiest_hour_of_a_call_center(write_dataset, aht_sec, accepted, refused, most_calls):
    load(write_dataset(busy_call_center(accepted, aht_sec)))
    assert problems_in(write_dataset(busy_call_center(refused, aht_sec))) == [
        f"demand.csv, satır 11: en yoğun saat için {refused} çağrı yazılmış, ama aht_sec "
        f"{aht_sec} iken bir saatte en fazla {most_calls} çağrı olabilir"
    ]


def test_only_the_busiest_hour_is_reported(write_dataset):
    files = busy_call_center(900, aht_sec=3600)
    files["demand.csv"] = files["demand.csv"].replace("\n0,8,10", "\n0,8,700")
    [problem] = problems_in(write_dataset(files))
    assert problem.startswith("demand.csv, satır 11: en yoğun saat için 900 çağrı yazılmış")


@pytest.mark.parametrize("calls, aht_sec", [(10_000, "fast"), ("ten", 3600)])
def test_busiest_hour_skips_broken_values(write_dataset, calls, aht_sec):
    assert len(problems_in(write_dataset(busy_call_center(calls, aht_sec)))) == 1


def write_sample(folder, dataset, **changes):
    """Copy a sample dataset, with some settings or whole columns set to another value."""
    settings = read_settings(dataset)
    settings |= {name: changes[name] for name in settings.keys() & changes.keys()}
    (folder / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    for table in ("demand", "staff", "availability", "shifts"):
        rows = [
            {name: str(changes.get(name, value)) for name, value in row.items()}
            for row in read_rows(dataset, table)
        ]
        lines = [",".join(rows[0].keys()), *(",".join(row.values()) for row in rows)]
        (folder / f"{table}.csv").write_text("\n".join(lines), encoding="utf-8")
    return folder


@pytest.mark.parametrize(
    "dataset, name, value",
    [
        ("callcenter", "volume", 1_000_000),
        ("callcenter", "volume", 1e300),
        ("callcenter", "max_occupancy", 1e-300),
        ("callcenter", "aht_sec", 1e308),
        ("callcenter", "shrinkage", 0.9999999999999999),
        ("cafe_small", "max_hours", 1e20),
        ("cafe_small", "min_staff_open", 1e20),
        ("cafe_small", "volume", 1e300),
        ("cafe_small", "wage_cents", 1e21),
        ("cafe_small", "penalty_short_cents", 1e17),
        ("cafe_small", "customers_per_staff_hour", 1e-310),
    ],
)
def test_absurd_number_is_refused_at_once(tmp_path, monkeypatch, dataset, name, value):
    # The staffing calculation could crash or never end with these numbers, so it may not start.
    monkeypatch.setattr("shiftsolver.loader.staff_requirements", None)
    folder = write_sample(tmp_path, dataset, **{name: value})
    start = time.perf_counter()
    problems = problems_in(folder)
    assert time.perf_counter() - start < 1
    assert all(f"{name} için yazılan" in problem for problem in problems)


@pytest.mark.parametrize(
    "dataset, most_staff_needed",
    [
        (
            "cafe_small",
            {
                "volume": 10_000,
                "customers_per_staff_hour": 0.1,
                "min_staff_open": 100,
                "open_start": 0,
                "open_end": 24,
            },
        ),
        ("callcenter", {"volume": 500, "aht_sec": 3600, "max_occupancy": 0.1, "shrinkage": 0.9}),
    ],
)
def test_all_limits_together_are_not_too_large_for_the_solver(
    tmp_path, dataset, most_staff_needed
):
    folder = write_sample(
        tmp_path,
        dataset,
        wage_cents=100_000,
        min_hours=168,
        max_hours=168,
        penalty_short_cents=10_000_000,
        penalty_sup_cents=10_000_000,
        penalty_min_hours_cents=10_000_000,
        **most_staff_needed,
    )
    inputs, _ = load(folder)
    assert validate(solve(**inputs).roster, **inputs).passed


# --- Files that cannot be used at all ---


@pytest.mark.parametrize("file_name", GOOD_FILES)
def test_missing_file(write_dataset, file_name):
    folder = write_dataset()
    (folder / file_name).unlink()
    assert problems_in(folder) == [f"{file_name}: dosya bulunamadı"]


@pytest.mark.parametrize("file_name", ["demand.csv", "staff.csv", "availability.csv", "shifts.csv"])
def test_empty_table(write_dataset, file_name):
    header = GOOD_FILES[file_name].splitlines()[0]
    assert problems_in(write_dataset({file_name: header})) == [
        f"{file_name}: başlığın altında hiç satır yok"
    ]
    assert problems_in(write_dataset({file_name: ""})) == [f"{file_name}: dosya boş"]


def test_semicolons_instead_of_commas(write_dataset):
    folder = write_dataset({"shifts.csv": GOOD_FILES["shifts.csv"].replace(",", ";")})
    assert problems_in(folder) == [
        "shifts.csv: sütunlar noktalı virgülle (;) ayrılmış, virgülle (,) ayrılmalı"
    ]


def test_file_that_is_not_utf8_text(write_dataset):
    folder = write_dataset()
    (folder / "staff.csv").write_bytes("Çağrı".encode("cp1254"))  # Turkish Windows encoding
    assert problems_in(folder) == [
        'staff.csv: UTF-8 metin dosyası değil; Excel\'de "CSV UTF-8" olarak kaydedin'
    ]


def test_file_that_cannot_be_opened(write_dataset):
    folder = write_dataset()
    (folder / "staff.csv").unlink()
    (folder / "staff.csv").mkdir()  # a folder with the name of the file
    assert problems_in(folder) == [
        "staff.csv: dosya açılamıyor; dosyayı ve okuma iznini kontrol edin"
    ]


def test_settings_must_be_name_value_pairs(write_dataset):
    assert problems_in(write_dataset({"settings.json": "[1, 2]"})) == [
        'settings.json: { } içinde "ad": değer çiftleri olmalı'
    ]


@pytest.mark.parametrize("digits", [400, 5000])  # Python itself refuses more than 4300 digits
def test_number_with_hundreds_or_thousands_of_digits(write_dataset, digits):
    number = "9" * digits
    demand = edited("demand.csv", "\n0,8,10", f"\n0,8,{number}")
    assert len(problems_in(write_dataset({"demand.csv": demand}))) == 1
    settings = edited("settings.json", '"open_end": 10', f'"open_end": {number}')
    [problem] = problems_in(write_dataset({"settings.json": settings}))
    assert problem.startswith("settings.json: open_end için yazılan ")


def test_missing_folder(tmp_path):
    [problem] = problems_in(tmp_path / "nowhere")
    assert problem.startswith("klasör bulunamadı: ")


# --- Several problems at once ---


def test_all_problems_are_shown_together(write_dataset):
    folder = write_dataset(
        {
            "staff.csv": edited("staff.csv", "S02,1500", "S02,abc"),
            "shifts.csv": edited("shifts.csv", "NIGHT,22,8", "NIGHT,25,14"),
        }
    )
    with pytest.raises(InputError) as caught:
        load(folder)
    assert str(caught.value) == (
        "3 sorun bulundu:\n"
        "- staff.csv, satır 3: wage_cents için yazılan 'abc' geçersiz; "
        "en az 1, en fazla 100000 olan bir tam sayı olmalı\n"
        "- shifts.csv, satır 3: start_hour için yazılan '25' geçersiz; "
        "en az 0, en fazla 23 olan bir tam sayı olmalı\n"
        "- shifts.csv, satır 3: length_hours için yazılan '14' geçersiz; "
        "en az 1, en fazla 12 olan bir tam sayı olmalı"
    )


def test_decimal_comma_is_noticed_even_with_an_empty_extra_column(write_dataset):
    demand = edited("demand.csv", "\n0,8,10", "\n0,8,37,5").replace("volume", "volume,")
    assert len(problems_in(write_dataset({"demand.csv": demand}))) == 1


def test_broken_staff_row_does_not_make_its_person_unknown(write_dataset):
    # S02 cannot be read because of the extra value, but availability.csv is fine.
    folder = write_dataset({"staff.csv": edited("staff.csv", "S02,1500", "S02,15,00")})
    assert problems_in(folder) == [
        "staff.csv, satır 3: sütun sayısından fazla değer var; ondalık sayıları noktayla "
        "yazın, örneğin 37.5"
    ]


def test_closed_hours_wait_until_the_opening_hours_are_fixed(write_dataset):
    folder = write_dataset({"settings.json": edited("settings.json", "10", "7")})
    assert len(problems_in(folder)) == 1


def test_call_centers_are_never_closed(write_dataset):
    demand = edited("demand.csv", "\n0,3,0", "\n0,3,5")
    inputs, _ = load(write_dataset({"settings.json": CALLCENTER, "demand.csv": demand}))
    assert inputs["need"][3] > 0
