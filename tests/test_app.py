"""Tests for the screen (app.py). Streamlit's AppTest opens the page without a browser.

The expected numbers of the sample datasets are in docs/SPEC.md, section 10.
"""

import json
from functools import cache
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from shiftsolver.compare import Comparison, Summary
from shiftsolver.loader import load
from shiftsolver.model import Solution
from test_datasets import DATA_FOLDER, read_rows

APP = DATA_FOLDER.parent / "app.py"
SMALL_CAFE = "Küçük kafe (8 kişi)"
STRESS_CAFE = "Personeli az kafe (6 kişi)"
CALL_CENTER = "Çağrı merkezi (40 kişi)"
OWN_FILES = "Kendi dosyalarım"
UNEXPECTED = "Beklenmeyen bir sorun oldu. Dosyalardaki çok büyük bir sayı buna yol açabilir."


def run(page):
    """Run the page again, as every click does, and make sure that it did not crash."""
    page.run(timeout=60)
    assert not page.exception
    assert UNEXPECTED not in boxes(page)
    return page


def open_page(data=SMALL_CAFE):
    page = run(AppTest.from_file(APP))
    page.radio[0].set_value(data)
    return run(page)


def press_button(page):
    page.button[0].click()
    return run(page)


def boxes(page):
    """Return the text of every coloured box on the page."""
    return [box.value for box in (*page.success, *page.info, *page.warning, *page.error)]


def lines(page):
    """Return the lines of plain text under the coloured boxes."""
    return [line for text in page.text for line in text.value.splitlines()]


# --- Sample datasets with the real solver ---


@cache
def solved_page(sample):
    """Return the page with a finished plan. It is kept, because solving takes seconds."""
    page = press_button(open_page(sample))
    if not any("OPTIMAL" in text for text in boxes(page)):
        pytest.skip("the time limit was reached, so the numbers may differ")
    return page


def test_page_opens_without_a_plan():
    page = open_page()
    assert page.radio[0].options == [SMALL_CAFE, STRESS_CAFE, CALL_CENTER, OWN_FILES]
    assert [button.label for button in page.button] == ["Planı hazırla"]
    assert not page.metric and not page.table and not page.dataframe


@pytest.mark.parametrize(
    "sample, dataset",
    [(SMALL_CAFE, "cafe_small"), (STRESS_CAFE, "cafe_stress"), (CALL_CENTER, "callcenter")],
)
def test_sample_names_have_the_right_number_of_people(sample, dataset):
    assert f"({len(read_rows(dataset, 'staff'))} kişi)" in sample


@pytest.mark.parametrize(
    "sample, numbers",
    [
        (SMALL_CAFE, ["3.668 €", "0", "0", "0"]),
        (CALL_CENTER, ["23.272 €", "0", "0", "0"]),
        (STRESS_CAFE, ["3.330 €", "44.000", "4.800", "0"]),
    ],
)
def test_wages_and_each_penalty_are_separate_numbers(sample, numbers):
    metrics = solved_page(sample).metric
    assert [metric.label for metric in metrics] == [
        "Toplam maaş",
        "Ceza: eksik personel",
        "Ceza: sorumlusuz saat",
        "Ceza: eksik sözleşme saati",
    ]
    assert [metric.value for metric in metrics] == numbers


@pytest.mark.parametrize(
    "sample, baseline, solver, conclusion",
    [
        (
            SMALL_CAFE,
            ["3.677 €", "13", "0", "0"],
            ["3.668 €", "0", "0", "0"],
            "Maaş tasarrufu: %0,2",
        ),
        (
            CALL_CENTER,
            ["23.680 €", "0", "0", "0"],
            ["23.272 €", "0", "0", "0"],
            "Maaş tasarrufu: %1,7",
        ),
        (
            STRESS_CAFE,
            ["2.959 €", "81", "24", "0"],
            ["3.330 €", "44", "16", "0"],
            "Tasarruf yüzdesi gösterilmiyor, çünkü solver'ın planında maaş daha düşük değil.",
        ),
    ],
)
def test_comparison_with_the_baseline(sample, baseline, solver, conclusion):
    page = solved_page(sample)
    comparison = page.table[1].value
    assert list(comparison["Basit yöntem"]) == baseline
    assert list(comparison["Solver"]) == solver
    assert conclusion in boxes(page)


def test_report_shows_every_rule_and_the_shortfalls():
    report = solved_page(STRESS_CAFE).table[0].value
    assert list(report["Tür"]) == ["Kesin"] * 6 + ["Esnek"] * 3
    assert list(report["Sonuç"]) == ["✅ Tamam"] * 6 + [
        "⚠️ 44 personel-saat eksik",
        "⚠️ 16 saat sorumlusuz",
        "✅ Tamam",
    ]
    # The numbers in the rules come from settings.json.
    assert "İki vardiya arasında en az 11 saat dinlenme var" in list(report["Kural"])
    assert "Herkesin haftada en az 2 izin günü var" in list(report["Kural"])


def test_loader_warning_is_shown_before_the_plan_is_made():
    page = open_page(STRESS_CAFE)
    assert len(page.warning) == 1
    assert lines(page) == [
        "• staff.csv: herkes birlikte en fazla 200 saat çalışabilir, ama 237 saat gerekiyor; "
        "bazı saatlerde personel eksik kalacak"
    ]
    assert not open_page(SMALL_CAFE).warning


# --- Everything else with a made-up solver result, so a test is fast and knows the roster ---


def made_up_solution(roster=(), status="OPTIMAL"):
    return Solution(status, list(roster), 0, 0, 0, 0, solve_seconds=1.5)


@pytest.fixture
def replace_solver(monkeypatch):
    """Return a function that lets the page use another function instead of solve()."""
    return lambda function: monkeypatch.setattr("shiftsolver.model.solve", function)


def roster_row(employee_id, day, shift_id, start, hours):
    return {
        "employee_id": employee_id,
        "day": day,
        "shift_id": shift_id,
        "start": start,
        "end": start + hours,
        "paid_hours": hours,
    }


def test_only_the_button_starts_the_solver(replace_solver):
    calls = []

    def count_calls(**inputs):
        calls.append(inputs)
        return made_up_solution()

    replace_solver(count_calls)
    page = open_page()
    assert len(calls) == 0
    press_button(page)
    run(page)  # any other click on the page
    assert len(calls) == 1
    assert page.metric  # the plan is still there


def test_a_plan_is_not_shown_for_other_data(replace_solver):
    replace_solver(lambda **inputs: made_up_solution())
    page = press_button(open_page(SMALL_CAFE))
    assert page.metric
    page.radio[0].set_value(STRESS_CAFE)
    assert not run(page).metric


def test_roster_has_day_names_and_clock_times(replace_solver):
    early_shifts = [roster_row(f"A0{day + 1}", day, "M0614", 6, 8) for day in range(7)]
    night_shift = roster_row("A08", 6, "N2206", 22, 8)
    replace_solver(lambda **inputs: made_up_solution([*early_shifts, night_shift]))
    roster = press_button(open_page(CALL_CENTER)).dataframe[0].value.to_dict("records")

    days = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
    assert [row["Gün"] for row in roster] == [*days, "Pazar"]
    assert roster[0] == {
        "Çalışan": "A01",
        "Gün": "Pazartesi",
        "Vardiya": "M0614",
        "Başlangıç": "06:00",
        "Bitiş": "14:00",
        "Ücretli saat": 8,
    }
    assert (roster[7]["Başlangıç"], roster[7]["Bitiş"]) == ("22:00", "06:00 (ertesi gün)")


def test_empty_roster_is_explained(replace_solver):
    replace_solver(lambda **inputs: made_up_solution())
    page = press_button(open_page())
    assert "Bu planda kimseye vardiya yazılmadı." in boxes(page)
    assert not page.dataframe


@pytest.mark.parametrize(
    "status, text",
    [
        ("OPTIMAL", "En iyi plan 1,5 saniyede bulundu (OPTIMAL)"),
        ("FEASIBLE", "Süre 1,5 saniyede doldu (FEASIBLE)"),
    ],
)
def test_status_and_solve_time(replace_solver, status, text):
    replace_solver(lambda **inputs: made_up_solution(status=status))
    page = press_button(open_page())
    assert [status in box for box in boxes(page)].count(True) == 1
    assert any(box.startswith(text) for box in boxes(page))


@pytest.mark.parametrize(
    "baseline, solver, conclusion",
    [
        ((100_000, 0, 0, 0), (87_700, 0, 0, 0), "Maaş tasarrufu: %12,3"),
        ((100_000, 0, 0, 0), (99_950, 0, 0, 0), "Maaş tasarrufu: %0,1"),
        ((100_000, 0, 0, 0), (99_951, 0, 0, 0), "Maaş tasarrufu: %0,1'den az"),
        ((100_000, 5, 0, 0), (100_000, 0, 0, 0), "solver'ın planında maaş daha düşük değil."),
        ((100_000, 0, 0, 0), (90_000, 1, 0, 0), "daha ucuz ama bazı eksikleri daha fazla."),
    ],
)
def test_saving_or_the_reason_why_there_is_none(
    replace_solver, monkeypatch, baseline, solver, conclusion
):
    replace_solver(lambda **inputs: made_up_solution())
    comparison = Comparison(Summary(*baseline), Summary(*solver))
    monkeypatch.setattr("shiftsolver.compare.compare", lambda *args, **inputs: comparison)
    page = press_button(open_page())
    assert any(text.endswith(conclusion) for text in boxes(page))


def test_broken_roster_is_reported_and_not_compared(replace_solver):
    # S06 is a student who can only start at 14:00 on weekdays.
    replace_solver(lambda **inputs: made_up_solution([roster_row("S06", 0, "M0715", 7, 8)]))
    page = press_button(open_page(SMALL_CAFE))
    results = list(page.table[0].value["Sonuç"])
    assert results[:6] == ["✅ Tamam", "❌ 1 ihlal"] + ["✅ Tamam"] * 4
    # S06 has 8 of at least 8 contract hours, all others have 0 of 24, 24, 24, 24, 24, 8 and 8.
    assert results[8] == "⚠️ 136 saat eksik"
    assert [box.value for box in page.error] == [
        "Plan en az bir kesin kuralı çiğniyor; bu planı kullanmayın."
    ]
    assert page.dataframe[1].value.to_dict("records") == [
        {
            "Çalışan": "S06",
            "Gün": "Pazartesi",
            "Vardiya": "M0715",
            "Başlangıç": "07:00",
            "Bitiş": "15:00",
            "Ücretli saat": 8,
            "Sorun": "vardiya 7-15, ama çalışan 14-19 arasında uygun",
        }
    ]
    assert len(page.table) == 1  # the report only, no comparison


FILES_MATCH = "Plandaki kişiler, günler ve vardiyalar dosyalarla uyuşuyor"
AVAILABLE = "Herkes yalnızca uygun olduğu saatlerde çalışıyor"
ONE_SHIFT_A_DAY = "Kimse aynı gün iki vardiyaya başlamıyor"
ENOUGH_REST = "İki vardiya arasında en az 11 saat dinlenme var"
MAX_HOURS = "Kimse haftalık en fazla saatini aşmıyor"
DAYS_OFF = "Herkesin haftada en az 2 izin günü var"


@pytest.mark.parametrize(
    "data, roster, broken_rules",
    [
        (SMALL_CAFE, [("S01", 0, "X0715", 7, 8)], [FILES_MATCH]),
        (SMALL_CAFE, [("S06", 0, "M0715", 7, 8)], [AVAILABLE]),
        (
            SMALL_CAFE,
            [("S01", 0, "M0712", 7, 5), ("S01", 0, "L1419", 14, 5)],
            [ONE_SHIFT_A_DAY, ENOUGH_REST],
        ),
        (CALL_CENTER, [("A01", 0, "L1422", 14, 8), ("A01", 1, "M0614", 6, 8)], [ENOUGH_REST]),
        (SMALL_CAFE, [("S07", day, "M0715", 7, 8) for day in range(3)], [MAX_HOURS]),
        (SMALL_CAFE, [("S01", day, "M0712", 7, 5) for day in range(6)], [DAYS_OFF]),
    ],
)
def test_the_right_rule_is_marked_with_all_its_rows(replace_solver, data, roster, broken_rules):
    replace_solver(lambda **inputs: made_up_solution([roster_row(*row) for row in roster]))
    page = press_button(open_page(data))
    rules = page.table[0].value.to_dict("records")
    assert [row["Kural"] for row in rules if row["Sonuç"] == "❌ 1 ihlal"] == broken_rules
    assert len(page.dataframe[1].value) == len(roster) * len(broken_rules)


def test_unexpected_error_is_turkish_on_the_screen_and_detailed_in_the_terminal(
    replace_solver, caplog
):
    def crash(**inputs):
        raise TypeError("incompatible function arguments")

    replace_solver(crash)
    page = open_page()
    page.button[0].click().run()
    assert boxes(page) == [UNEXPECTED]
    assert not page.exception and not page.metric
    assert "incompatible function arguments" in caplog.text


# --- Uploaded files ---

FILE_NAMES = ["staff.csv", "availability.csv", "shifts.csv", "demand.csv", "settings.json"]


def sample_files(dataset="cafe_small", **settings):
    """Return the files of a sample dataset as {name: text}, with some settings changed."""
    files = {name: (DATA_FOLDER / dataset / name).read_text("utf-8") for name in FILE_NAMES}
    files["settings.json"] = json.dumps(json.loads(files["settings.json"]) | settings)
    return files


def upload(files):
    """Open the page and upload files, given as (name, text) pairs."""
    page = open_page(OWN_FILES)
    page.file_uploader[0].set_value([(name, text.encode(), "") for name, text in files])
    return run(page)


def test_upload_starts_with_a_privacy_note():
    page = open_page(OWN_FILES)
    assert len(page.info) == 1
    assert "gerçek kişi adı veya başka kişisel veri yüklemeyin" in page.info[0].value
    assert not page.button


def test_uploaded_files_give_the_same_plan_as_the_sample():
    page = press_button(upload(sample_files().items()))
    sample = solved_page(SMALL_CAFE)
    assert page.dataframe[0].value.equals(sample.dataframe[0].value)
    for uploaded_table, sample_table in zip(page.table, sample.table, strict=True):
        assert uploaded_table.value.equals(sample_table.value)


@pytest.mark.parametrize(
    "names, expected_lines",
    [
        (["staff.csv"], ["• availability.csv", "• shifts.csv", "• demand.csv", "• settings.json"]),
        ([*FILE_NAMES[1:], "staff (1).csv"], ["• staff (1).csv", "• staff.csv"]),
        ([*FILE_NAMES, "staff.csv"], ["• staff.csv"]),
    ],
)
def test_wrong_set_of_files_is_explained(names, expected_lines):
    files = sample_files()
    page = upload([(name, files.get(name, "")) for name in names])
    assert lines(page) == expected_lines
    assert not page.button


def test_file_with_an_unknown_name_is_reported_and_not_used(monkeypatch, tmp_path):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    page = upload([*sample_files().items(), ("../staff.csv", "x")])
    assert lines(page) == ["• ../staff.csv"]
    assert page.button  # the other five files are fine
    assert list(tmp_path.rglob("*")) == []


def test_all_problems_in_the_files_are_shown_together():
    files = sample_files()
    files["staff.csv"] = files["staff.csv"].replace("S01,2000,24,40,1", "S01,2000,50,40,1")
    files["demand.csv"] = files["demand.csv"].replace("0,7,30", "0,7,*çok*")
    page = upload(files.items())
    assert lines(page) == [
        "• demand.csv, satır 9: volume için yazılan '*çok*' geçersiz; 0 veya daha büyük bir "
        "sayı olmalı",
        "• staff.csv, satır 2: min_hours (50), max_hours (40) değerinden büyük olamaz",
    ]
    assert [box.value for box in page.error] == ["Bu veriyle plan yapılamaz. Şunları düzeltin:"]
    assert not page.button


@pytest.mark.parametrize("staff", [None, "not a table"])
def test_uploaded_files_are_deleted_right_after_the_check(monkeypatch, tmp_path, staff):
    folders = []

    def load_and_remember(folder):
        folders.append(Path(folder))
        assert sorted(path.name for path in Path(folder).iterdir()) == sorted(FILE_NAMES)
        return load(folder)

    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr("shiftsolver.loader.load", load_and_remember)
    files = sample_files() if staff is None else sample_files() | {"staff.csv": staff}
    page = upload(files.items())
    assert bool(page.error) == (staff is not None)
    assert folders[-1].parent == tmp_path
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("in_file, used", [(5, 5), (60, 60), (60.5, 60), (3600, 60)])
def test_solver_runs_for_at_most_60_seconds(replace_solver, in_file, used):
    limits = []

    def remember_limit(**inputs):
        limits.append(inputs["settings"]["time_limit_sec"])
        return made_up_solution()

    replace_solver(remember_limit)
    page = press_button(upload(sample_files(time_limit_sec=in_file).items()))
    assert limits == [used]
    assert any(f"time_limit_sec {in_file} yazıyor" in box for box in boxes(page)) == (
        in_file > used
    )
    assert page.metric


@pytest.mark.parametrize("people, shifts, fits", [(60, 12, True), (61, 1, False), (1, 13, False)])
def test_size_limits(people, shifts, fits):
    files = sample_files()
    files["staff.csv"] = "employee_id,wage_cents,min_hours,max_hours,is_supervisor\n" + "".join(
        f"P{number},1500,0,40,1\n" for number in range(people)
    )
    files["availability.csv"] = "employee_id,day,earliest_start,latest_end\nP0,0,7,19\n"
    files["shifts.csv"] = "shift_id,start_hour,length_hours\n" + "".join(
        f"T{number},{number},8\n" for number in range(shifts)
    )
    page = upload(files.items())
    assert bool(page.button) == fits
    message = f"Dosyalarda {people} kişi ve {shifts} vardiya çeşidi var."
    assert any(message in box.value for box in page.error) == (not fits)


@pytest.mark.parametrize(
    "setting, message",
    [
        (
            {"time_limit_sec": 0.0001},
            "0.0001 saniyede plan bulunamadı; settings.json dosyasındaki time_limit_sec "
            "değerini artırın veya daha az vardiya çeşidiyle deneyin.",
        ),
        (
            {"penalty_short_cents": 10**17},
            "Plan yapılamıyor; dosyalarda çok büyük bir sayı olabilir "
            "(solver durumu: MODEL_INVALID).",
        ),
    ],
)
def test_solver_explains_why_there_is_no_plan(setting, message):
    page = press_button(upload(sample_files(**setting).items()))
    assert [box.value for box in page.error] == [message]
    assert not page.metric
