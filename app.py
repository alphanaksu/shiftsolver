"""The ShiftSolver screen (docs/SPEC.md, sections 3.6 and 8).

User interface only: the modules in shiftsolver/ do all the calculations. Everything the
visitor reads is in Turkish.

Streamlit runs this file again from top to bottom after every click. A finished plan is
therefore kept in st.session_state, and the solver only runs when its button is pressed.
"""

import logging
import tempfile
from pathlib import Path

import streamlit as st

from shiftsolver.baseline import build_baseline
from shiftsolver.compare import compare
from shiftsolver.loader import InputError, load
from shiftsolver.model import NoRosterError, solve
from shiftsolver.validate import validate

DATA_FOLDER = Path(__file__).parent / "data"
SAMPLES = {
    "Küçük kafe (8 kişi)": "cafe_small",
    "Personeli az kafe (6 kişi)": "cafe_stress",
    "Çağrı merkezi (40 kişi)": "callcenter",
}
OWN_FILES = "Kendi dosyalarım"
FILE_NAMES = ("staff.csv", "availability.csv", "shifts.csv", "demand.csv", "settings.json")

# Visitors share one small server, so nobody may keep it busy for long. A time limit alone is
# not enough: many shift templates fill the memory before the solver even starts.
MAX_FILE_MB = 1
MAX_PEOPLE = 60
MAX_SHIFTS = 12
MAX_SOLVE_SECONDS = 60

DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")

# The hard rules of the validator report. The numbers come from settings.json.
HARD_RULES = {
    "V0": "Plandaki kişiler, günler ve vardiyalar dosyalarla uyuşuyor",
    "V3": "Herkes yalnızca uygun olduğu saatlerde çalışıyor",
    "V4": "Kimse aynı gün iki vardiyaya başlamıyor",
    "V5": "İki vardiya arasında en az {min_rest_hours} saat dinlenme var",
    "V6": "Kimse haftalık en fazla saatini aşmıyor",
    "V7": "Herkesin haftada en az {min_days_off} izin günü var",
}


def main():
    st.set_page_config(page_title="ShiftSolver", layout="wide")
    st.title("ShiftSolver")
    st.write(
        "Saat saat ihtiyaca ve kimin ne zaman çalışabileceğine bakar, kurallara uyan "
        "en uygun haftalık vardiya planını hazırlar."
    )
    try:
        show_page()
    except Exception:
        # The details only help a developer, so they go to the terminal and not to the screen.
        logging.exception("Unexpected error")
        st.error("Beklenmeyen bir sorun oldu. Dosyalardaki çok büyük bir sayı buna yol açabilir.")


def show_page():
    inputs = choose_data()
    if inputs is None:
        return
    if st.button("Planı hazırla", type="primary"):
        st.session_state.plan = make_plan(inputs)

    plan = st.session_state.get("plan")
    if plan and plan["inputs"] == inputs:  # a plan for other data is not shown
        show_summary(plan["solution"])
        show_roster(plan["solution"].roster)
        show_report(plan["report"], inputs["settings"])
        if plan["comparison"]:
            show_comparison(plan["comparison"])


# --- Data and plan ---


def choose_data():
    """Let the visitor choose a dataset and check it. Returns None if there is no usable data."""
    choice = st.radio("Veri seçin", [*SAMPLES, OWN_FILES], horizontal=True)
    try:
        if choice == OWN_FILES:
            files = ask_for_files()
            if files is None:
                return None
            inputs, warnings = load_files(files)
        else:
            inputs, warnings = load(DATA_FOLDER / SAMPLES[choice])
    except InputError as error:
        show_messages(st.error, "Bu veriyle plan yapılamaz. Şunları düzeltin:", error.problems)
        return None

    people, shifts = len(inputs["staff"]), len(inputs["shifts"])
    if people > MAX_PEOPLE or shifts > MAX_SHIFTS:
        st.error(
            f"Bu ekran en fazla {MAX_PEOPLE} kişi ve {MAX_SHIFTS} vardiya çeşidi kabul ediyor. "
            f"Dosyalarda {people} kişi ve {shifts} vardiya çeşidi var."
        )
        return None
    if warnings:
        show_messages(st.warning, "Plan yapılabilir, ama şunu bilin:", warnings)
    limit_solve_time(inputs["settings"])
    return inputs


def ask_for_files():
    """Show the upload box. Returns {name: content}, or None until all five files are there."""
    st.info(
        "Lütfen gerçek kişi adı veya başka kişisel veri yüklemeyin; S01 gibi uydurma adlar "
        "kullanın. Dosyalarınız kalıcı olarak saklanmaz."
    )
    uploads = st.file_uploader(
        f"Beş dosyayı birlikte seçin: {', '.join(FILE_NAMES)}",
        type=["csv", "json"],
        accept_multiple_files=True,
        max_upload_size=MAX_FILE_MB,
    )
    names = [upload.name for upload in uploads]
    unknown = [name for name in names if name not in FILE_NAMES]
    repeated = [name for name in FILE_NAMES if names.count(name) > 1]
    missing = [name for name in FILE_NAMES if name not in names]
    if unknown:
        show_messages(st.warning, "Adı tanınmayan dosyalar kullanılmadı:", unknown)
    if repeated:
        show_messages(st.error, "Birden fazla kez yüklenenler var, eskisini kaldırın:", repeated)
    if missing and uploads:
        show_messages(st.info, "Eksik dosyalar:", missing)
    if missing or repeated:
        return None
    return {upload.name: upload.getvalue() for upload in uploads if upload.name in FILE_NAMES}


def load_files(files):
    """Check uploaded files. load() reads a folder, so they get one that is deleted right away."""
    with tempfile.TemporaryDirectory() as folder:
        for name, content in files.items():
            (Path(folder) / name).write_bytes(content)
        return load(folder)


def limit_solve_time(settings):
    if settings["time_limit_sec"] > MAX_SOLVE_SECONDS:
        st.info(
            f"settings.json dosyasında time_limit_sec {settings['time_limit_sec']} yazıyor, ama "
            f"bu ekranda solver en fazla {MAX_SOLVE_SECONDS} saniye çalışır."
        )
        settings["time_limit_sec"] = MAX_SOLVE_SECONDS


def make_plan(inputs):
    """Run the solver, the validator and the comparison. Returns None if there is no plan."""
    with st.spinner("Solver en iyi planı arıyor..."):
        try:
            solution = solve(**inputs)
        except NoRosterError as error:
            st.error(str(error))
            return None
        report = validate(solution.roster, **inputs)
        comparison = None
        if report.passed:  # a roster that breaks a hard rule cannot be compared
            comparison = compare(build_baseline(**inputs), solution, **inputs)
    return {"inputs": inputs, "solution": solution, "report": report, "comparison": comparison}


# --- Parts of the page ---


def show_messages(box, heading, messages):
    """Show a coloured heading with one line of plain text per message.

    The messages can contain values from the files. st.text shows them exactly as they are;
    the coloured box would turn signs such as * into formatting.
    """
    box(heading)
    st.text("\n".join(f"• {message}" for message in messages))


def show_summary(solution):
    st.subheader("Özet")
    seconds = turkish(solution.solve_seconds, 1)
    if solution.status == "OPTIMAL":
        st.success(
            f"En iyi plan {seconds} saniyede bulundu (OPTIMAL): maaş ve ceza puanı toplamı "
            "daha düşük bir plan yok."
        )
    else:
        st.warning(
            f"Süre {seconds} saniyede doldu (FEASIBLE): plan kesin kurallara uyuyor, ama "
            "daha iyisi olabilir."
        )

    columns = st.columns(4)
    columns[0].metric("Toplam maaş", euros(solution.wage_cents))
    columns[1].metric("Ceza: eksik personel", points(solution.short_penalty_cents))
    columns[2].metric("Ceza: sorumlusuz saat", points(solution.sup_penalty_cents))
    columns[3].metric("Ceza: eksik sözleşme saati", points(solution.min_hours_penalty_cents))
    st.caption(
        "Cezalar puandır, gerçek para değildir; solver'a hangi eksiğin daha önemli olduğunu söyler."
    )


def show_roster(roster):
    st.subheader("Haftalık plan")
    if not roster:
        st.info("Bu planda kimseye vardiya yazılmadı.")
        return
    st.dataframe([roster_row(row) for row in roster], hide_index=True)


def roster_row(row):
    return {
        "Çalışan": row["employee_id"],
        "Gün": DAYS[row["day"]],
        "Vardiya": row["shift_id"],
        "Başlangıç": clock(row["start"]),
        "Bitiş": clock(row["end"]),
        "Ücretli saat": row["paid_hours"],
    }


def show_report(report, settings):
    st.subheader("Hakem raporu")
    st.caption(
        "Hakem, planı solver'dan bağımsız olarak yeniden kontrol eder. Kesin kurallar "
        "çiğnenemez. Esnek kurallarda eksik kalabilir, ama her eksik ceza puanı getirir."
    )

    # Every rule with the number of problems, and how that number is written if it is not 0.
    rows = [
        ("Kesin", rule.format(**settings), len(report.violations[code]), "❌ {} ihlal")
        for code, rule in HARD_RULES.items()
    ]
    staff = sum(report.short.values())
    supervisor = len(report.supshort)
    contract = sum(report.minshort.values())
    rows += [
        ("Esnek", "Her saatte yeterli personel var", staff, "⚠️ {} personel-saat eksik"),
        ("Esnek", "Her saatte bir sorumlu var", supervisor, "⚠️ {} saat sorumlusuz"),
        ("Esnek", "Herkes sözleşmedeki en az saatine ulaşıyor", contract, "⚠️ {} saat eksik"),
    ]
    st.table(
        [
            {"Tür": kind, "Kural": rule, "Sonuç": problem.format(count) if count else "✅ Tamam"}
            for kind, rule, count, problem in rows
        ],
        hide_index=True,
    )

    broken = [
        {**roster_row(row), "Sorun": violation.message}
        for violations in report.violations.values()
        for violation in violations
        for row in violation.rows
    ]
    if broken:
        st.error("Plan en az bir kesin kuralı çiğniyor; bu planı kullanmayın.")
        st.dataframe(broken, hide_index=True)


def show_comparison(comparison):
    st.subheader("Basit yöntemle karşılaştırma")
    st.caption(
        "Basit yöntem (baseline), boş saatleri sırayla doldurur ve geri dönüp düzeltmez. "
        "Solver'ın ne kazandırdığını görmek için yanına konur."
    )
    baseline, solver = comparison.baseline, comparison.solver
    names = ("Eksik personel-saat", "Sorumlusuz saat", "Eksik sözleşme saati")
    st.table(
        {
            "": ["Toplam maaş", *names],
            "Basit yöntem": [euros(baseline.wage_cents), *map(str, baseline.shortfalls)],
            "Solver": [euros(solver.wage_cents), *map(str, solver.shortfalls)],
        },
        hide_index=True,
    )

    saving = comparison.wage_saving_percent
    if saving is not None:
        # A saving that would be rounded to %0,0 would look like no saving at all.
        percent = turkish(saving, 1) if saving >= 0.05 else "0,1'den az"
        st.success(f"Maaş tasarrufu: %{percent}")
    elif solver.wage_cents >= baseline.wage_cents:
        st.info("Tasarruf yüzdesi gösterilmiyor, çünkü solver'ın planında maaş daha düşük değil.")
    else:
        st.info(
            "Tasarruf yüzdesi gösterilmiyor, çünkü solver'ın planı daha ucuz ama bazı eksikleri "
            "daha fazla."
        )


# --- How numbers and hours are written ---


def turkish(number, decimals=0):
    """Write 23272.5 as 23.272,5: the point and the comma are the other way round."""
    return f"{number:,.{decimals}f}".translate(str.maketrans(",.", ".,"))


def euros(cents):
    return f"{turkish(cents / 100)} €"


def points(cents):
    """Penalties are set in cents too, but they are points: 100000 becomes 1.000."""
    return turkish(cents / 100)


def clock(hour):
    """Write 7 as 07:00. Hours above 24 are on the next day, so 30 is 06:00."""
    return f"{hour:02}:00" if hour <= 24 else f"{hour - 24:02}:00 (ertesi gün)"


main()
