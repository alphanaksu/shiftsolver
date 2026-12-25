"""Put a finished plan into one Excel file (docs/SPEC.md, section 8 item 7).

Nothing is calculated here: every number comes from the modules that made the plan. The day
names and the table rows are also used by app.py, so the file and the screen always agree.
"""

import re
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font

DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
STATUS = {
    "OPTIMAL": "En iyi plan (OPTIMAL)",
    "FEASIBLE": "Süre doldu, daha iyisi olabilir (FEASIBLE)",
}

# How Excel shows a cell. The cell itself holds the plain number, so it can be summed and sorted.
COUNT = "#,##0"
EUROS = '#,##0.00 "€"'
POINTS = '#,##0 "puan"'
PERCENT = "0.0%"
SMALL_PERCENT = "0.00%"  # with one decimal, a small saving would look like no saving at all
SECONDS = '0.0 "saniye"'
TEXT = "@"
BOLD = Font(name="Calibri", size=11, bold=True)  # Excel's standard font, but bold

# Everything that an Excel file cannot contain, for example the invisible character \x01.
FORBIDDEN = re.compile(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
MAX_WIDTH = 40  # characters; one very long name must not push the other columns away


def build_excel(solution, coverage, comparison):
    """Return the finished plan as the content of an .xlsx file (bytes).

    The arguments are the results of solve(), measure_coverage() and compare() for one week.
    """
    book = Workbook()
    _fill_summary(book.active, solution, coverage, comparison)
    _add_table(
        book,
        "Haftalık plan",
        [roster_row(row) for row in solution.roster],
        if_empty="Bu planda kimseye vardiya yazılmadı.",
    )
    _add_table(
        book,
        "Saat saat",
        [hour_row(hour) for hour in coverage.hours if not is_closed(hour)],
        if_empty="Bu hafta hiçbir saatte kimse gerekmiyor.",
    )
    _add_table(book, "Kişiler", [employee_row(person) for person in coverage.employees])

    file = BytesIO()  # a file in memory; openpyxl deletes its own temporary files right away
    book.save(file)
    return file.getvalue()


# --- Table rows, the same ones for the screen and for Excel ---


def roster_row(row):
    return {
        "Çalışan": row["employee_id"],
        "Gün": DAYS[row["day"]],
        "Vardiya": row["shift_id"],
        "Başlangıç": clock(row["start"]),
        "Bitiş": clock(row["end"]),
        "Ücretli saat": row["paid_hours"],
    }


def hour_row(hour):
    day, start = divmod(hour["t"], 24)
    return {
        "Gün": DAYS[day],
        "Saat": clock(start),
        "Gereken": hour["need"],
        "Çalışan": hour["scheduled"],
        "Eksik": hour["short"],
        "Fazla": hour["over"],
        "Sorumlu": hour["supervisors_on_duty"],
    }


def employee_row(person):
    return {
        "Çalışan": person["employee_id"],
        "Saat": person["hours"],
        "En az": person["min_hours"],
        "En fazla": person["max_hours"],
    }


def is_closed(hour):
    """Nobody is needed and nobody works, for example at night in a cafe."""
    return hour["need"] == 0 and hour["scheduled"] == 0


def clock(hour):
    """Write 7 as 07:00. Hours above 24 are on the next day, so 30 is 06:00."""
    return f"{hour:02}:00" if hour <= 24 else f"{hour - 24:02}:00 (ertesi gün)"


# --- Sheets ---


def _fill_summary(sheet, solution, coverage, comparison):
    """Write three small tables. The penalties have their own, because points are not money."""
    simple, solver = comparison.baseline, comparison.solver
    tables = {
        ("Bilgi", "Değer"): [
            ("Toplam maaş", EUROS, solution.wage_cents / 100),
            ("Tam karşılanan saatler", PERCENT, _share(coverage.covered_percent)),
            ("Tam karşılanan saat sayısı", COUNT, coverage.covered_hours),
            ("Personel gereken saat sayısı", COUNT, coverage.open_hours),
            ("Eksik personel-saat", COUNT, solver.missing_staff_hours),
            ("Sorumlusuz saat", COUNT, solver.hours_without_supervisor),
            ("Eksik sözleşme saati", COUNT, solver.hours_below_minimum),
            ("Fazla personel-saat", COUNT, coverage.total_over),
            ("Plan durumu", TEXT, STATUS[solution.status]),
            ("Hesaplama süresi", SECONDS, solution.solve_seconds),
        ],
        ("Ceza puanları (gerçek para değildir)", "Değer"): [
            ("Ceza: eksik personel", POINTS, solution.short_penalty_cents / 100),
            ("Ceza: sorumlusuz saat", POINTS, solution.sup_penalty_cents / 100),
            ("Ceza: eksik sözleşme saati", POINTS, solution.min_hours_penalty_cents / 100),
        ],
        ("Karşılaştırma", "Basit yöntem", "Solver"): [
            ("Toplam maaş", EUROS, simple.wage_cents / 100, solver.wage_cents / 100),
            ("Eksik personel-saat", COUNT, simple.missing_staff_hours, solver.missing_staff_hours),
            (
                "Sorumlusuz saat",
                COUNT,
                simple.hours_without_supervisor,
                solver.hours_without_supervisor,
            ),
            ("Eksik sözleşme saati", COUNT, simple.hours_below_minimum, solver.hours_below_minimum),
            ("Maaş tasarrufu", SMALL_PERCENT, None, _share(comparison.wage_saving_percent)),
        ],
    }
    sheet.title = "Özet"
    sheet.freeze_panes = "A2"
    for heading, rows in tables.items():
        _add_row(sheet, heading, bold=True)
        for name, number_format, *values in rows:
            _add_row(sheet, [name, *values], number_format)
        sheet.append([])  # an empty row
    for column, width in {"A": 38, "B": 24, "C": 20}.items():
        sheet.column_dimensions[column].width = width


def _add_table(book, title, rows, if_empty=""):
    """Add a sheet with one table. The keys of the rows are the heading."""
    sheet = book.create_sheet(title)
    if rows:
        _add_row(sheet, rows[0].keys(), bold=True)
        sheet.freeze_panes = "A2"  # the heading stays visible while scrolling
    else:
        _add_row(sheet, [if_empty])
    for row in rows:
        _add_row(sheet, row.values())
    for column in sheet.columns:
        longest = max(len(str(cell.value)) for cell in column)
        sheet.column_dimensions[column[0].column_letter].width = min(longest, MAX_WIDTH) + 3


def _add_row(sheet, values, number_format=COUNT, bold=False):
    """Write the values under the last row. Text stays text, even if it looks like a formula."""
    sheet.append([_clean(value) if isinstance(value, str) else value for value in values])
    for cell in sheet[sheet.max_row]:
        cell.number_format = number_format
        if bold:
            cell.font = BOLD
        if isinstance(cell.value, str):
            cell.data_type = "s"  # openpyxl makes a formula of "=1+1" and an error of "#N/A"
            cell.number_format = TEXT  # Excel would make a formula of it when someone edits it


def _clean(text):
    """Replace every character that would make openpyxl or Excel refuse the file."""
    return FORBIDDEN.sub("\ufffd", text)


def _share(percent):
    """Excel stores 57 % as 0.57. None means that there is nothing to show."""
    return "–" if percent is None else percent / 100
