"""The ShiftSolver screen (docs/SPEC.md, sections 3.6 and 8).

User interface only: the modules in shiftsolver/ do all the calculations. Everything the
visitor reads is in Turkish.

Streamlit runs this file again from top to bottom after every click. A finished plan is
therefore kept in st.session_state, and the solver only runs when its button is pressed.
"""

import logging
import tempfile
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from shiftsolver.baseline import build_baseline
from shiftsolver.compare import compare
from shiftsolver.coverage import measure_coverage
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
SHORT_DAYS = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")  # they also fit on a phone

# The kinds of hours in the week table: name, colour on a light page, colour on a dark page.
# Colour-blind people can also tell the orange ones from the rest, and those have a ▼ as well.
HOUR_KINDS = (
    ("Fazla", "#9dc8f7", "#1757ac"),
    ("Tam", "#efefef", "#383838"),
    ("1 eksik", "#c75000", "#be4c00"),
    ("2 eksik", "#963a00", "#ff996c"),
    ("3+ eksik", "#672600", "#fedcce"),
)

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
        st.error("Beklenmeyen bir sorun oldu. Sayfayı yenileyip yeniden deneyin.")


def show_page():
    inputs = choose_data()
    if inputs is None:
        return
    if st.button("Planı hazırla", type="primary"):
        st.session_state.plan = make_plan(inputs)

    plan = st.session_state.get("plan")
    if plan and plan["inputs"] == inputs:  # a plan for other data is not shown
        show_summary(plan["solution"], plan["coverage"])
        if plan["coverage"]:
            show_coverage(plan["coverage"])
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
    """Run the solver, check its roster and measure it. Returns None if there is no plan."""
    with st.spinner("Solver en iyi planı arıyor..."):
        try:
            solution = solve(**inputs)
        except NoRosterError as error:
            st.error(str(error))
            return None
        report = validate(solution.roster, **inputs)
        coverage = comparison = None
        if report.passed:  # a roster that breaks a hard rule is not measured or compared
            coverage = measure_coverage(solution.roster, inputs["staff"], inputs["need"])
            comparison = compare(build_baseline(**inputs), solution, **inputs)
    return {
        "inputs": inputs,
        "solution": solution,
        "report": report,
        "coverage": coverage,
        "comparison": comparison,
    }


# --- Parts of the page ---


def show_messages(box, heading, messages):
    """Show a coloured heading with one line of plain text per message.

    The messages can contain values from the files. st.text shows them exactly as they are;
    the coloured box would turn signs such as * into formatting.
    """
    box(heading)
    st.text("\n".join(f"• {message}" for message in messages))


def show_summary(solution, coverage):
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
    if coverage:
        columns = st.columns(4)
        columns[0].metric(
            "Tam karşılanan saatler",
            percentage(coverage.covered_percent),
            delta=f"{coverage.covered_hours} / {coverage.open_hours} saat",
            delta_color="off",
            delta_arrow="off",
        )
        columns[1].metric("Eksik personel-saat", turkish(coverage.total_short))
        columns[2].metric("Fazla personel-saat", turkish(coverage.total_over))
        st.caption(
            "Kimsenin eksik olmadığı saat tam karşılanmış sayılır; kimsenin gerekmediği saatler "
            "hesaba katılmaz. Personel-saat, bir kişinin bir saatidir: 2 saat boyunca 3 kişi "
            "eksikse 6 personel-saat eksiktir."
        )


def show_coverage(coverage):
    st.subheader("Saat saat durum")
    open_hours = [hour_row(hour) for hour in coverage.hours if not is_closed(hour)]
    if not open_hours:
        st.info("Bu hafta hiçbir saatte kimse gerekmiyor.")
        return
    st.caption(
        "Her kutuda çalışan / gereken kişi sayısı yazar; ▼ o saatte kişi eksik demektir. Ayrıntı "
        "için kutunun üstüne gelin veya kutuya dokunun. Kimsenin gerekmediği saatler tabloda boş "
        "kalır, alttaki listede ise yoktur."
    )
    st.plotly_chart(draw_week(coverage.hours), config={"displayModeBar": False})

    hours, employees = st.columns([3, 2])
    hours.markdown("**Saat saat liste**")
    hours.dataframe(open_hours, hide_index=True)
    employees.markdown("**Kişi başına haftalık saat**")
    employees.dataframe([employee_row(person) for person in coverage.employees], hide_index=True)


def draw_week(hours):
    """Draw the week like a calendar: a column for every day and a row for every hour."""

    def table(cell):
        """Return cell(hour) for the whole week, as 24 rows of 7 days."""
        return [[cell(hours[24 * day + hour]) for day in range(7)] for hour in range(24)]

    colour = 2 if st.context.theme.type == "dark" else 1
    kinds = len(HOUR_KINDS)
    # Plotly blends the colours of a scale. Each one is listed at the start and at the end of
    # its step, so there is nothing to blend.
    colour_scale = [
        [(position + end) / kinds, kind[colour]]
        for position, kind in enumerate(HOUR_KINDS)
        for end in (0, 1)
    ]
    week = go.Heatmap(
        x=SHORT_DAYS,
        y=[clock(hour) for hour in range(24)],
        z=table(hour_kind),
        text=table(hour_text),
        texttemplate="%{text}",
        hovertext=table(hour_details),
        hovertemplate="%{hovertext}<extra></extra>",
        hoverlabel={"align": "left"},
        xgap=2,
        ygap=2,
        zmin=-0.5,
        zmax=kinds - 0.5,
        colorscale=colour_scale,
        colorbar={
            "orientation": "h",
            "x": 0,
            "xanchor": "left",
            "xpad": 0,
            "y": 1.05,
            "yanchor": "bottom",
            "lenmode": "pixels",
            "len": 280,
            "thickness": 12,
            "outlinewidth": 0,
            "tickvals": list(range(kinds)),
            "ticktext": [kind[0] for kind in HOUR_KINDS],
        },
    )
    figure = go.Figure(week)
    # Without dragmode=False a finger on the table could not scroll the page on a phone.
    figure.update_layout(height=620, margin={"l": 0, "r": 0, "t": 50, "b": 0}, dragmode=False)
    figure.update_xaxes(side="top", fixedrange=True, showgrid=False, ticks="")
    figure.update_yaxes(autorange="reversed", fixedrange=True, showgrid=False, ticks="")
    return figure


def is_closed(hour):
    """Nobody is needed and nobody works, for example at night in a cafe."""
    return hour["need"] == 0 and hour["scheduled"] == 0


def hour_kind(hour):
    """Return the position in HOUR_KINDS. None leaves the cell empty."""
    if is_closed(hour):
        return None
    if hour["short"]:
        return 1 + min(hour["short"], 3)
    return 0 if hour["over"] else 1


def hour_text(hour):
    if is_closed(hour):
        return ""
    # No space before the sign: Plotly makes the text smaller for every extra character.
    return f"{hour['scheduled']}/{hour['need']}" + ("▼" if hour["short"] else "")


def hour_details(hour):
    day, start = divmod(hour["t"], 24)
    title = f"<b>{DAYS[day]} {clock(start)}–{clock(start + 1)}</b>"
    if is_closed(hour):
        return f"{title}<br>Kimse gerekmiyor"
    lines = [title, f"Gereken: {hour['need']}", f"Çalışan: {hour['scheduled']}"]
    if hour["short"]:
        lines.append(f"Eksik: {hour['short']}")
    if hour["over"]:
        lines.append(f"Fazla: {hour['over']}")
    lines.append(f"Sorumlu: {hour['supervisors_on_duty']}")
    return "<br>".join(lines)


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


def percentage(number):
    """Write 57.14 as %57,1 and 100 as %100. None means that there is nothing to measure."""
    return "–" if number is None else f"%{turkish(number, 1).removesuffix(',0')}"


def clock(hour):
    """Write 7 as 07:00. Hours above 24 are on the next day, so 30 is 06:00."""
    return f"{hour:02}:00" if hour <= 24 else f"{hour - 24:02}:00 (ertesi gün)"


main()
