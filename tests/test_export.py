"""Tests for shiftsolver/export.py (docs/SPEC.md, section 8 item 7).

Every test reads the finished file back with openpyxl and looks at what is really in it.
"""

from dataclasses import replace
from io import BytesIO

import pytest
from openpyxl import load_workbook

from shiftsolver.baseline import build_baseline
from shiftsolver.compare import Comparison, Summary, compare
from shiftsolver.coverage import measure_coverage
from shiftsolver.export import DAYS, build_excel, clock
from shiftsolver.loader import load
from shiftsolver.model import Solution, solve
from shiftsolver.validate import validate
from test_datasets import DATA_FOLDER, DATASETS
from test_validate import MON, SUN, need_in, person, row

# A small plan in which every number is different, so a number in the wrong place is noticed.
# S01 works on Monday from 8 to 16, and A01 from Sunday 22:00 to Monday 06:00.
STAFF = [person("S01", min_hours=24, is_supervisor=1), person("A01", max_hours=20)]
ROSTER = [row("S01", MON, "DAY"), row("A01", SUN, "NIGHT")]
# Two people are needed on Monday at 8 and 9, one from 10 to 13 and one on Sunday at 22.
NEED = [2 if slot in (8, 9) else 1 if slot in (10, 11, 12, 166) else 0 for slot in range(168)]
SOLUTION = Solution("OPTIMAL", ROSTER, 24_050, 200_000, 30_000, 320_000, solve_seconds=1.234)
COMPARISON = Comparison(baseline=Summary(32_000, 7, 8, 20), solver=Summary(24_050, 2, 1, 16))


def export(roster=ROSTER, staff=STAFF, need=NEED, comparison=COMPARISON, status="OPTIMAL"):
    """Export a small plan and return the file as openpyxl reads it."""
    solution = replace(SOLUTION, roster=roster, status=status)
    return read(build_excel(solution, measure_coverage(roster, staff, need), comparison))


def read(content):
    return load_workbook(BytesIO(content))


def rows(sheet):
    return [list(row) for row in sheet.values]


def table(sheet):
    """Return the rows under the heading as dictionaries."""
    heading, *others = sheet.values
    return [dict(zip(heading, row)) for row in others]


# --- The four sheets ---


def test_sheets_are_in_turkish_and_the_summary_comes_first():
    book = export()
    assert book.sheetnames == ["Özet", "Haftalık plan", "Saat saat", "Kişiler"]
    assert book.active.title == "Özet"


def test_summary():
    assert rows(export()["Özet"]) == [
        ["Bilgi", "Değer", None],
        ["Toplam maaş", 240.5, None],
        ["Tam karşılanan saatler", pytest.approx(4 / 6), None],
        ["Tam karşılanan saat sayısı", 4, None],  # Monday at 10, 11 and 12, and Sunday at 22
        ["Personel gereken saat sayısı", 6, None],
        ["Eksik personel-saat", 2, None],
        ["Sorumlusuz saat", 1, None],
        ["Eksik sözleşme saati", 16, None],
        ["Fazla personel-saat", 10, None],  # Monday 0 to 6 and 13 to 16, and Sunday at 23
        ["Plan durumu", "En iyi plan (OPTIMAL)", None],
        ["Hesaplama süresi", 1.234, None],
        [None, None, None],
        ["Ceza puanları (gerçek para değildir)", "Değer", None],
        ["Ceza: eksik personel", 2000, None],
        ["Ceza: sorumlusuz saat", 300, None],
        ["Ceza: eksik sözleşme saati", 3200, None],
        [None, None, None],
        ["Karşılaştırma", "Basit yöntem", "Solver"],
        ["Toplam maaş", 320, 240.5],
        ["Eksik personel-saat", 7, 2],
        ["Sorumlusuz saat", 8, 1],
        ["Eksik sözleşme saati", 20, 16],
        ["Maaş tasarrufu", None, pytest.approx(79.5 / 320)],
    ]


def test_roster_with_a_night_shift():
    assert rows(export()["Haftalık plan"]) == [
        ["Çalışan", "Gün", "Vardiya", "Başlangıç", "Bitiş", "Ücretli saat"],
        ["S01", "Pazartesi", "DAY", "08:00", "16:00", 8],
        ["A01", "Pazar", "NIGHT", "22:00", "06:00 (ertesi gün)", 8],
    ]


def test_hour_by_hour_without_the_closed_hours():
    """The last night of the week also counts on Monday morning, because the week repeats."""
    assert rows(export()["Saat saat"]) == [
        ["Gün", "Saat", "Gereken", "Çalışan", "Eksik", "Fazla", "Sorumlu"],
        *(["Pazartesi", f"0{hour}:00", 0, 1, 0, 1, 0] for hour in range(6)),
        ["Pazartesi", "08:00", 2, 1, 1, 0, 1],
        ["Pazartesi", "09:00", 2, 1, 1, 0, 1],
        *(["Pazartesi", f"{hour}:00", 1, 1, 0, 0, 1] for hour in (10, 11, 12)),
        *(["Pazartesi", f"{hour}:00", 0, 1, 0, 1, 1] for hour in (13, 14, 15)),
        ["Pazar", "22:00", 1, 1, 0, 0, 0],
        ["Pazar", "23:00", 0, 1, 0, 1, 0],
    ]


def test_hours_of_every_person():
    assert rows(export()["Kişiler"]) == [
        ["Çalışan", "Saat", "En az", "En fazla"],
        ["S01", 8, 24, 40],
        ["A01", 8, 0, 20],
    ]


def test_every_day_has_its_own_name():
    book = export([row("A01", day, "DAY") for day in range(7)])
    assert [shift["Gün"] for shift in table(book["Haftalık plan"])] == [
        "Pazartesi",
        "Salı",
        "Çarşamba",
        "Perşembe",
        "Cuma",
        "Cumartesi",
        "Pazar",
    ]


@pytest.mark.parametrize(
    "hour, text", [(0, "00:00"), (9, "09:00"), (24, "24:00"), (25, "01:00 (ertesi gün)")]
)
def test_clock(hour, text):
    assert clock(hour) == text


# --- Wages, points and the other numbers ---


def test_every_number_has_its_own_unit():
    formats = {}
    for name, *cells in export()["Özet"].iter_rows():
        for cell in cells:
            if isinstance(cell.value, (int, float)):
                formats.setdefault(name.value, set()).add(cell.number_format)
    whole_number, euros, points = "#,##0", '#,##0.00 "€"', '#,##0 "puan"'
    assert formats == {
        "Toplam maaş": {euros},
        "Tam karşılanan saatler": {"0.0%"},
        "Tam karşılanan saat sayısı": {whole_number},
        "Personel gereken saat sayısı": {whole_number},
        "Eksik personel-saat": {whole_number},
        "Sorumlusuz saat": {whole_number},
        "Eksik sözleşme saati": {whole_number},
        "Fazla personel-saat": {whole_number},
        "Hesaplama süresi": {'0.0 "saniye"'},
        "Ceza: eksik personel": {points},
        "Ceza: sorumlusuz saat": {points},
        "Ceza: eksik sözleşme saati": {points},
        "Maaş tasarrufu": {"0.00%"},
    }


def test_wages_and_penalties_are_never_added_up():
    cells = [cell for sheet in export() for line in sheet.iter_rows() for cell in line]
    values = [cell.value for cell in cells]
    assert 240.5 + 2000 + 300 + 3200 not in values
    assert 2000 + 300 + 3200 not in values
    assert not any(cell.data_type == "f" for cell in cells)  # no formula does it either


@pytest.mark.parametrize(
    "status, text",
    [
        ("OPTIMAL", "En iyi plan (OPTIMAL)"),
        ("FEASIBLE", "Süre doldu, daha iyisi olabilir (FEASIBLE)"),
    ],
)
def test_status(status, text):
    assert ["Plan durumu", text, None] in rows(export(status=status)["Özet"])


@pytest.mark.parametrize(
    "solver, saving",
    [
        (Summary(24_000, 7, 8, 20), 0.25),
        (Summary(31_999, 7, 8, 20), pytest.approx(1 / 32_000)),  # small, but not rounded to 0
        (Summary(32_000, 7, 8, 20), "–"),  # not cheaper
        (Summary(24_000, 8, 8, 20), "–"),  # cheaper, but with more missing staff
    ],
)
def test_wage_saving(solver, saving):
    comparison = Comparison(COMPARISON.baseline, solver)
    assert rows(export(comparison=comparison)["Özet"])[-1] == ["Maaş tasarrufu", None, saving]


# --- Weeks in which something is empty ---


def test_empty_roster_is_explained():
    book = export(roster=[])
    assert rows(book["Haftalık plan"]) == [["Bu planda kimseye vardiya yazılmadı."]]
    assert [person["Saat"] for person in table(book["Kişiler"])] == [0, 0]
    assert ["Tam karşılanan saatler", 0, None] in rows(book["Özet"])  # 0 %, and not "–"
    hours = table(book["Saat saat"])
    assert [hour["Gereken"] for hour in hours] == [2, 2, 1, 1, 1, 1]
    assert all(hour["Çalışan"] == 0 and hour["Eksik"] == hour["Gereken"] for hour in hours)


def test_week_without_any_need_is_explained():
    book = export(roster=[], need=need_in([]))
    assert rows(book["Saat saat"]) == [["Bu hafta hiçbir saatte kimse gerekmiyor."]]
    assert ["Tam karşılanan saatler", "–", None] in rows(book["Özet"])


# --- Names from an uploaded file ---


def export_name(name):
    """Export a plan in which a person and a shift have this name. Return the three cells."""
    shift = {**row("S01", MON, "DAY"), "employee_id": name, "shift_id": name}
    book = export(roster=[shift], staff=[person(name)])
    return book["Haftalık plan"]["A2"], book["Haftalık plan"]["C2"], book["Kişiler"]["A2"]


@pytest.mark.parametrize(
    "name",
    [
        "=1+1",
        '=HYPERLINK("http://example.com","S01")',
        "+1+1",
        "-1",
        "@SUM(1)",
        "#N/A",
        "#REF!",
        "007",
        "1E5",
        "TRUE",
        "07:00",
        "Ayşe 😀",
        "two\nlines\tand a tab",
    ],
)
def test_a_name_is_always_plain_text(name):
    """The format "@" (text) also keeps it as text when someone edits the cell in Excel."""
    for cell in export_name(name):
        assert (cell.value, cell.data_type, cell.number_format) == (name, "s", "@")


@pytest.mark.parametrize(
    "character",
    ["\x00", "\x01", "\x08", "\x0b", "\x0c", "\x0e", "\x1f", "\ud800", "\ufffe", "\uffff"],
)
def test_characters_that_break_an_excel_file_are_replaced(character):
    """openpyxl stops at some of them. The others would give a file that does not open."""
    for cell in export_name(f"S{character}01"):
        assert cell.value == "S\ufffd01"


# --- How the sheets look ---


def test_heading_is_bold_and_stays_visible():
    for sheet in export():
        assert sheet.freeze_panes == "A2"
        heading, first_row = sheet[1], sheet[2]
        assert all(cell.font.bold for cell in heading if cell.value)
        assert not any(cell.font.bold for cell in first_row)
        assert {cell.font.name for cell in (*heading, *first_row)} == {"Calibri"}


def test_columns_are_wide_enough_for_their_text():
    for sheet in export():
        for column in sheet.columns:
            texts = [cell.value for cell in column if isinstance(cell.value, str)]
            width = sheet.column_dimensions[column[0].column_letter].width
            assert width > max(map(len, texts))


def test_a_very_long_name_does_not_make_the_column_endless():
    name = "S" * 40_000
    sheet = export(roster=[{**ROSTER[0], "employee_id": name}], staff=[person(name)])["Kişiler"]
    assert sheet["A2"].value == "S" * 32_767  # the most that an Excel cell can hold
    assert sheet.column_dimensions["A"].width == 43


def test_no_file_is_left_on_the_disk(tmp_path, monkeypatch):
    """openpyxl uses a temporary file for every sheet, so this checks that they are gone."""
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    export()
    assert list(tmp_path.iterdir()) == []


# --- Sample datasets with the real solver ---


@pytest.mark.parametrize("dataset", DATASETS)
def test_datasets_agree_with_the_modules_that_made_the_numbers(dataset):
    inputs, _ = load(DATA_FOLDER / dataset)
    solution = solve(**inputs)
    report = validate(solution.roster, **inputs)
    coverage = measure_coverage(solution.roster, inputs["staff"], inputs["need"])
    comparison = compare(build_baseline(**inputs), solution, **inputs)
    book = read(build_excel(solution, coverage, comparison))
    shifts, hours, people = (table(book[name]) for name in book.sheetnames[1:])

    # Every row is there, in the same order.
    assert [
        (shift["Çalışan"], DAYS.index(shift["Gün"]), shift["Vardiya"], shift["Ücretli saat"])
        for shift in shifts
    ] == [
        (row["employee_id"], row["day"], row["shift_id"], row["paid_hours"])
        for row in solution.roster
    ]
    slots = [24 * DAYS.index(hour["Gün"]) + int(hour["Saat"][:2]) for hour in hours]
    for heading, key in {
        "Gereken": "need",
        "Çalışan": "scheduled",
        "Eksik": "short",
        "Fazla": "over",
        "Sorumlu": "supervisors_on_duty",
    }.items():
        exported = dict(zip(slots, (hour[heading] for hour in hours)))
        assert [exported.get(hour["t"], 0) for hour in coverage.hours] == [
            hour[key] for hour in coverage.hours
        ]
    assert [tuple(person.values()) for person in people] == [
        tuple(person.values()) for person in coverage.employees
    ]

    # Summing a column in Excel gives the number of the summary, and the referee agrees.
    summary = {name: value for name, value, _ in reversed(rows(book["Özet"])) if name}
    missing = {person["Çalışan"]: max(0, person["En az"] - person["Saat"]) for person in people}
    assert summary["Eksik personel-saat"] == sum(hour["Eksik"] for hour in hours)
    assert summary["Eksik personel-saat"] == sum(report.short.values())
    assert summary["Fazla personel-saat"] == sum(hour["Fazla"] for hour in hours)
    assert summary["Sorumlusuz saat"] == len(report.supshort)
    assert summary["Eksik sözleşme saati"] == sum(missing.values())
    assert summary["Tam karşılanan saatler"] == pytest.approx(
        summary["Tam karşılanan saat sayısı"] / summary["Personel gereken saat sayısı"]
    )

    # Wages and penalties are the solver's, but in euros and points instead of cents.
    assert 100 * summary["Toplam maaş"] == pytest.approx(solution.wage_cents)
    assert 100 * summary["Ceza: eksik personel"] == solution.short_penalty_cents
    assert 100 * summary["Ceza: sorumlusuz saat"] == solution.sup_penalty_cents
    assert 100 * summary["Ceza: eksik sözleşme saati"] == solution.min_hours_penalty_cents
