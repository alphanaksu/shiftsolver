# ShiftSolver — Specification (v0.1)

Status: everything in this document is built: `loader.py` (section 3), `requirements.py` (section 4), `model.py` (sections 5–8), `validate.py` (section 6), `baseline.py` (section 9), `compare.py` (section 8 item 5), `coverage.py` (section 8 items 2 and 3), `export.py` (section 8 item 7), the sample datasets (section 10) and `app.py` (section 8). Every module (`requirements.py`, `model.py`, `validate.py`,
`loader.py`, `baseline.py`, `compare.py`, `coverage.py`, `export.py`, `app.py`) is built from this document. If code and spec disagree, fix one of them
on purpose, never silently.

---

## 1. Purpose and scope

**Goal.** Given hourly demand and staff availability, produce the cheapest one-week roster that
meets coverage and labor rules, in two modes:

- **Café mode**: demand is customers per hour.
- **Call-center mode**: demand is calls per hour, converted to agents with Erlang C.

**In scope (v0.1)**
- One week (7 days × 24 hours), 1-hour time slots.
- Shifts chosen from a fixed list of templates (overnight shifts allowed).
- Soft coverage, soft supervisor rule and soft weekly minimum hours (penalties); the other labor
  rules are hard.
- A single interchangeable role, plus a "supervisor" flag.

**Out of scope (v0.1)**
- Multiple weeks, multiple skills or roles with separate demand, shift preferences, fairness
  terms, overtime premiums, unpaid breaks, holidays, real personal data.

---

## 2. Notation

| Symbol | Meaning |
|---|---|
| `E` | set of employees |
| `Sup ⊆ E` | employees flagged as supervisors |
| `D = {0..6}` | days, 0 = Monday |
| `T = {0..167}` | hour slots of the week, `t = 24·d + h` (h = 0..23) |
| `S` | set of shift templates |
| `start_s`, `len_s` | start hour (0..23) and length in hours of template `s` |
| `I = D × S` | shift instances; instance `i = (d, s)` starts at `a_i = 24·d + start_s` and ends at `b_i = a_i + len_s` |
| `cover(i)` | slots covered by `i`: `{ (a_i + k) mod 168 : k = 0..len_s−1 }` |
| `need_t` | staff required in slot `t` (section 4) |
| `w_e` | hourly wage of employee `e`, in integer cents |
| `R` | minimum rest between shifts, hours (default 11) |
| `OFF` | minimum days off per week (default 2) |
| `P_cov` | penalty per missing staff-hour, in cents (default 100 000 = 1000 €) |
| `P_sup` | penalty per hour without a supervisor, in cents (default 30 000 = 300 €) |
| `P_min` | penalty per hour below an employee's `min_hours`, in cents (default 20 000 = 200 €) |

**Time wraps.** Slot indices are taken mod 168, so a Sunday 22:00–06:00 shift covers Monday
00:00–06:00 of the same week. This assumes the week repeats (a standard cyclic roster).

---

## 3. Inputs

Each dataset is a folder `data/<name>/` with five files. All data is synthetic.

### 3.1 `settings.json`

| Key | Mode | Meaning | Default | Allowed |
|---|---|---|---|---|
| `mode` | both | `"cafe"` or `"callcenter"` | required | |
| `open_start`, `open_end` | cafe | opening hours, e.g. 7 and 19 (closed hours need 0) | 0, 24 | int, `0 ≤ open_start < open_end ≤ 24` |
| `customers_per_staff_hour` | cafe | productivity, `p` | 20 | 0.1..1000 |
| `min_staff_open` | cafe | minimum staff while open, `m` | 2 | int 0..100 |
| `aht_sec` | callcenter | average handle time | 300 | > 0 and ≤ 3600 |
| `sl_target` | callcenter | service level target | 0.80 | ≥ 0 and < 1 |
| `sl_seconds` | callcenter | answer-within threshold `T_sl` | 20 | 0..3600 |
| `max_occupancy` | callcenter | cap on agent busy fraction | 0.85 | 0.1..1 |
| `shrinkage` | callcenter | fraction of paid time not on the phones | 0.30 | 0..0.9 |
| `min_rest_hours` | both | `R` | 11 | int 0..156 |
| `min_days_off` | both | `OFF` | 2 | int 0..7 |
| `penalty_short_cents` | both | `P_cov` | 100000 | int 0..10000000 |
| `penalty_sup_cents` | both | `P_sup` | 30000 | int 0..10000000 |
| `penalty_min_hours_cents` | both | `P_min` | 20000 | int 0..10000000 |
| `time_limit_sec` | both | solver time limit | 30 | > 0 and ≤ 3600 |

156 is the most rest a 12-hour shift can have, because the week repeats after 168 hours.
Settings of the other mode are ignored. (`json` is in Python's standard library, so this adds no
dependency.)

### 3.2 `demand.csv`

| Column | Type | Rule |
|---|---|---|
| `day` | int 0..6 | 0 = Monday |
| `hour` | int 0..23 | |
| `volume` | number 0..10000 | café: customers in that hour; call center: calls in that hour |

Exactly 168 rows (one per slot), in any order. Hours outside café opening hours must have `volume = 0`.
In a call center, the busiest hour may have at most 500 calls in progress at once on average:
`volume · aht_sec / 3600 ≤ 500` (section 3.6).

### 3.3 `staff.csv`

| Column | Type | Rule |
|---|---|---|
| `employee_id` | str | unique, e.g. `S01` (synthetic ids, no real names) |
| `wage_cents` | int 1..100000 | cents per paid hour |
| `min_hours` | int 0..168 | weekly minimum (soft, see C6) |
| `max_hours` | int `min_hours`..168 | weekly maximum (hard, see C6) |
| `is_supervisor` | 0/1 | 1 = counts toward the supervisor rule |

### 3.4 `availability.csv`

| Column | Type | Rule |
|---|---|---|
| `employee_id` | str | must exist in `staff.csv` |
| `day` | int 0..6 | |
| `earliest_start` | int 0..23 | |
| `latest_end` | int 1..48, > `earliest_start` | values above 24 mean spill into the next day (30 = 06:00 next day) |

A day with **no row means unavailable** that day. At most one row per person per day.

### 3.5 `shifts.csv`

| Column | Type | Rule |
|---|---|---|
| `shift_id` | str | unique, e.g. `M0715` |
| `start_hour` | int 0..23 | |
| `length_hours` | int 1..12 | paid hours (breaks are not modeled) |

### 3.6 Input validation (before solving)

`shiftsolver/loader.py` reads the five files, checks them and returns `(inputs, warnings)`. `inputs`
fits `solve(**inputs)` and `validate(roster, **inputs)`.

**Fail** (`InputError`) if a rule in sections 3.1 to 3.5 is broken, for example: demand has ≠ 168 rows
or duplicates; any id in availability is unknown; `min_hours > max_hours`; a template runs longer than
12 h; café demand is positive while closed; a person has two availability rows for one day; a window
ends before it starts; a number is above its limit; a file or column is missing; a table has no rows; a
value is empty or is text where a number is expected; a CSV uses `;` instead of `,`.

**Warn** (do not fail) if total `max_hours` of all staff is below total `need_t` (guaranteed
understaffing), if no supervisor exists, or if `settings.json` has an unknown name (probably a typing
mistake, so the default is used instead).

**Messages** are in plain Turkish. File, column and setting names stay as they are in the files, for
example `min_hours`. All problems are collected and shown together. Each names the file, the row as
Excel shows it (the header is row 1) and the problem. A check that needs a broken value or an unreadable
file is skipped until that is fixed, so a broken value is reported once. A wrong id is reported for
every row that uses it. Extra columns and empty rows are ignored, but a row with more values than the
header fails, because `37,5` would be read as 37.

**Upper limits.** The files can come from any visitor, so every number has an upper limit. The limits
are generous for a real café or call center and only stop absurd numbers. Without them, 10^300 calls per
hour kept `load` busy without end, because Erlang C counts up one agent at a time (section 4.2), and
`max_hours` = 10^20 gave a technical error in the solver.

- **Busiest hour.** Limits on the single values are not enough, because the time of Erlang C grows with
  `volume · aht_sec`. 10000 calls and 3600 seconds are each allowed, but together they took 38 seconds
  with the strictest targets. So a call center may have at most 500 calls in progress at once. That is
  6000 calls of 5 minutes in one hour; the sample has 6.5 at once. The slowest allowed week takes about
  0.6 seconds. Only the busiest hour is reported.
- **All limits together.** With every value at its limit the total cost is about 1.7 · 10^14 cents. The
  solver can count up to 9.2 · 10^18, so the limits are also low enough in combination.

### 3.7 Uploads (`app.py`)

A visitor can choose a sample dataset or upload their own five files.

- **Names.** The files are recognised by their exact names (section 3). Missing files, files that were
  uploaded twice and files with another name are listed on the screen; the last kind is not used.
- **Nothing is kept.** `load` reads a folder, so the files are written to a temporary folder that is
  deleted right after the check. They never go into the repository. The data itself is only in the
  server's memory while the visitor has the page open. The same is true for the Excel file (section 8
  item 7). While it is being made, openpyxl uses a temporary file for each sheet and deletes it right away.
- **Personal data.** The page asks visitors to use made-up names and not to upload real personal data.
- **Limits.** The app is not deployed (section 11, decision 38). On a public server all visitors would
  share one small machine, so an upload may have at most 60 people, 12 shift templates and 1 MB per file.
  The solver runs for at most 60 seconds; a higher `time_limit_sec` is lowered to 60 and the page says so.

**Why a time limit is not enough.** `time_limit_sec` only limits the search, not the building of the
model, and the number of rest rules (C5) grows with the square of the number of templates. Measured with
a limit of 1 second: 40 people with 100 templates is only 6 KB of files, but took 8 seconds and 1 GB of
memory. The largest sample has 40 people and 7 templates.

---

## 4. Staff requirement per slot (`requirements.py`)

Output: integer vector `need_t`, `t ∈ T`.

### 4.1 Café mode

In words: when the café is open, we need enough people for the customers, and never fewer than
the minimum crew. When closed, we need nobody.

```
need_t = 0                                   if slot t is outside [open_start, open_end)
need_t = max( m , ceil( volume_t / p ) )     otherwise
```

### 4.2 Call-center mode (Erlang C)

In words: calls arrive randomly and agents are shared; we look for the smallest number of agents
`N` such that enough calls are answered within `T_sl` seconds and agents are not overloaded, then
add extra people because agents are not on the phone all the time (breaks, training: shrinkage).

For a slot with `λ` calls per hour and handle time `AHT` seconds:

```
A        = λ · AHT / 3600                         # offered load in Erlangs
P_wait   = ErlangC(N, A)
         =  [ A^N / N! · N/(N−A) ]  /  [ Σ_{k=0}^{N−1} A^k / k!  +  A^N / N! · N/(N−A) ]     (needs N > A)
SL(N)    = 1 − P_wait · exp( −(N − A) · T_sl / AHT )
occ(N)   = A / N

N*       = smallest integer N > A  with  SL(N) ≥ sl_target  AND  occ(N) ≤ max_occupancy
need_t   = ceil( N* / (1 − shrinkage) )           (and need_t = 0 if λ = 0)
```

**Worked example (also the first unit test).** λ = 120 calls/h, AHT = 300 s, `T_sl` = 20 s:

- A = 120 · 300 / 3600 = **10 Erlangs**
- N = 11: SL = 0.362 · N = 12: SL = 0.607 · N = 13: SL = 0.766 · **N = 14: P_wait = 0.1741,
  SL = 1 − 0.1741 · e^(−4·20/300) = 1 − 0.1741 · 0.7659 = 0.867 ≥ 0.80**, occupancy 10/14 = 0.714 ≤ 0.85 ✔
- N\* = 14, so `need = ceil(14 / 0.70) = 20`.

Other checkpoints (from the same formulas): λ = 10 → 5, λ = 30 → 8, λ = 60 → 12, λ = 156 → 25.

**Implementation notes.**
- Before every `ceil`, the value is rounded to 9 decimals. Otherwise floating-point noise adds a
  person: λ = 200 gives N\* = 21, and 21 / 0.70 is computed as 30.000000000000004 → 31 instead of 30.
- `ErlangC` is computed with the equivalent Erlang B recursion, because `A^N / N!` overflows for
  large teams.

---

## 5. Decision variables

| Variable | Domain | Meaning |
|---|---|---|
| `x[e,i]` | {0,1} | employee `e` works shift instance `i = (d,s)` |
| `short[t]` | integer ≥ 0 | missing staff in slot `t` |
| `supshort[t]` | {0,1} | slot `t` has `need_t > 0` but no supervisor on duty |
| `minshort[e]` | integer ≥ 0 | hours employee `e` is below `min_hours_e` |

Derived: `worked[e,d] = Σ_s x[e,(d,s)]` (0 or 1 by C4).

---

## 6. Constraints

Each constraint has: the rule in words, the math, the validator check that re-verifies it
independently of the solver (CLAUDE.md rule: every constraint gets a validator check and a test).

### C1 — Coverage (soft)
**Words.** In every hour, people on shift plus the shortfall must reach the requirement. Being
short is allowed but penalised in the objective; being over-staffed is allowed and only costs wages.
There is no upper limit on staff per hour; extra people are shown in the coverage table (section 8).
```
Σ_{e∈E} Σ_{i : t ∈ cover(i)} x[e,i]  +  short[t]  ≥  need_t        ∀ t ∈ T
```
**Validator V1.** Recount staff per slot from the roster; report `short_t = max(0, need_t − staffed_t)`.
Someone with two overlapping shifts (which already fails V4 or V5) counts as one person.
**Test.** Tiny instance with one worker and need 2 in one hour → `short = 1`.

### C2 — Supervisor present (soft)
**Words.** Every hour that needs staff must have at least one supervisor on shift; otherwise pay a penalty.
```
Σ_{e∈Sup} Σ_{i : t ∈ cover(i)} x[e,i]  +  supshort[t]  ≥  1        ∀ t with need_t > 0
```
Supervisors also count toward the headcount in C1.
**Validator V2.** Per slot with `need_t > 0`, count supervisors on shift.
**Test.** Only non-supervisors available → `supshort = 1` for every open hour.

### C3 — Availability (hard)
**Words.** A person can work a shift only if the whole shift fits inside that day's availability window.
```
x[e,(d,s)] = 0   unless  earliest_start[e,d] ≤ start_s   and   start_s + len_s ≤ latest_end[e,d]
```
(No row for `(e,d)` = never.) The window applies to the day the shift **starts**.
**Validator V3.** Each rostered shift must lie inside its window.
**Test.** Employee unavailable Monday → no Monday shift for them.

### C4 — At most one shift per day (hard)
```
Σ_{s∈S} x[e,(d,s)]  ≤  1        ∀ e ∈ E, d ∈ D
```
**Validator V4.** No employee has two shifts starting the same day.
**Test.** One worker, two overlapping templates, need 2 → solver may not use both.

### C5 — Minimum rest between shifts (hard)
**Words.** After a shift ends, the same person cannot start another until `R` hours have passed.
Computed on the wrapped week, so Sunday night → Monday morning is covered. Two instances `i ≠ j`
**conflict** if one starts before the other has finished plus the rest time:
```
conflict(i,j)  ⇔  (a_j − a_i) mod 168  <  len_i + R     OR     (a_i − a_j) mod 168  <  len_j + R

x[e,i] + x[e,j]  ≤  1        ∀ e ∈ E, ∀ conflicting pairs (i,j)
```
This also forbids overlapping shifts. Example with R = 11: a 14–22 shift on Monday conflicts with a 06–14
shift on Tuesday (gap 8 h) but not with a 14–22 shift on Tuesday (gap 16 h).
**Validator V5.** For each employee, sort shifts by start; compute every end→next-start gap (including
last shift → first shift of next week, +168); each must be ≥ R.
**Test.** Evening shift followed by morning shift is rejected; evening followed by evening is allowed.

### C6 — Weekly hours (maximum hard, minimum soft)
**Words.** Nobody works more than their maximum. Everybody should reach their minimum; every hour
below it is allowed but penalised, so one person with little availability cannot block the whole roster.
```
Σ_{i=(d,s)} len_s · x[e,i]  ≤  max_hours_e                        ∀ e ∈ E     (hard)
Σ_{i=(d,s)} len_s · x[e,i]  +  minshort[e]  ≥  min_hours_e        ∀ e ∈ E     (soft)
```
With the minimum soft, an empty roster satisfies every hard rule, so a valid input is never infeasible.
**Validator V6.** Sum paid hours per employee. Above `max_hours` → fail. Below `min_hours` → not a
failure; report `minshort_e = max(0, min_hours_e − hours_e)`.
**Tests.** `max_hours = 8` → at most one 8-hour shift. `min_hours = 24` but available on only 2 days
with 8-hour shifts → a roster is returned with 16 hours and `minshort = 8`.

### C7 — Minimum days off (hard)
```
Σ_{d∈D} worked[e,d]  ≤  7 − OFF        ∀ e ∈ E
```
**Validator V7.** Count working days (by shift start day) per employee.
**Test.** With OFF = 2, nobody works 6 days even if demand exists.

### Integrity checks (validator V0)
Each assignment refers to a known employee and template, and `day` is 0..6; no duplicate `(e,d,s)` rows.
`start`, `end` and `paid_hours` must match the template (a missing value counts as a mismatch).

A broken row fails V0 and is left out of all other checks, so an unknown employee cannot make an
empty hour look covered. A duplicate row is counted once.

---

## 7. Objective

Minimise total cost in integer cents (CP-SAT needs integers):

```
min   Σ_{e∈E} Σ_{i=(d,s)} w_e · len_s · x[e,i]          (wages)
    + P_cov · Σ_{t∈T} short[t]                          (understaffing penalty)
    + P_sup · Σ_{t∈T} supshort[t]                       (missing-supervisor penalty)
    + P_min · Σ_{e∈E} minshort[e]                       (hours-below-minimum penalty)
```

**Priorities.** Hour for hour: customers (1000 €), then supervisor (300 €), then contract minimum
(200 €). These are weights, not a strict order: four hours without a supervisor (1200 €) weigh more
than one missing staff-hour (1000 €).

**Why these sizes.** The most expensive single shift in the sample data costs 192 € (8 h × 24 €). Every
penalty is above that, so the solver never leaves a gap just to save the wage of one extra shift.
Check this again if wages or shift lengths grow (12 h × 24 € = 288 € is already above `P_min`).

The weights are settings, so the owner can explore the trade-off ("what does one hour of missing
coverage cost me?"). Penalties are points that express priority, not real money.

---

## 8. Outputs

1. **Roster table**: `employee_id, day, shift_id, start, end, paid_hours`. `start` is the hour of the day
   (0..23) and `end = start + paid_hours`, so a night shift 22–06 has `end = 30` (as in section 3.4).
2. **Hourly coverage table** (`coverage.py`): one row for each of the 168 hours with `t, need, scheduled,
   short, over, supervisors_on_duty`, where `short = max(0, need − scheduled)` and
   `over = max(0, scheduled − need)`. The week is cyclic, so a Sunday night shift also counts on Monday
   morning.
3. **KPIs**: wages, the three penalties, total short staff-hours, total over-staffed hours, hours without
   a supervisor, hours below contract minimum, % of required hours fully covered, hours per employee,
   solver status (`OPTIMAL / FEASIBLE / INFEASIBLE`; `INFEASIBLE` would mean a bug, see C6), solve time.
   - Wages and penalties are not added up. Penalties are points, not money (section 7), so the sum would
     look like a bill that nobody has to pay.
   - A required hour needs at least one person. It is fully covered if nobody is missing. A missing
     supervisor does not change this, because those hours have their own number. If nobody is needed all
     week, there is no %. `coverage.py` returns the % without rounding.
4. **Validator report**: pass/fail for the hard rules (V0, V3–V5, V6 maximum, V7) with violating rows
   listed; amounts for the soft rules (V1, V2, V6 minimum).
5. **Baseline comparison** (`compare.py`): greedy vs solver on separate rows: wages, missing staff-hours, hours
   without a supervisor, hours below contract minimum. A % saving is shown for wages only, and only
   when the solver's wages are lower and none of its three shortfall numbers is higher than the
   baseline's. Otherwise "cheaper" could simply mean "left more gaps". The total including penalties is
   not shown here, because penalties are not real money and would make the saving look misleading.
   Equal wages give no %. The shortfalls of both rosters are counted by `validate.py`; a roster that
   breaks a hard rule is an error and is not compared. The % is returned without rounding.
6. **Plotly heatmap**: need vs scheduled per day × hour, drawn like a calendar with the days across and
   the hours down; shortfalls highlighted.
7. **Excel export** (`export.py`, openpyxl): one `.xlsx` file with four sheets, all in Turkish.
   - `Özet`: the KPIs of item 3, except the hours per employee. The three penalties are points in a small
     table of their own, away from the wages. The comparison of item 5 is below them.
   - `Haftalık plan`: the roster of item 1.
   - `Saat saat`: the hourly table of item 2, without the hours in which nobody is needed and nobody works.
   - `Kişiler`: the hours of every employee next to their contract limits.
   - `export.py` calculates nothing. The numbers come from the solution, `coverage.py` and `compare.py`,
     which takes the shortfalls from `validate.py`. The screen uses the same table rows, so both always agree.
   - A number is stored as a number, and €, puan and % are only its format, so it can be summed and sorted.
     The wage saving has two decimals here, so a small saving does not look like 0. Clock times are text as
     on the screen, because "06:00 (ertesi gün)" is not a plain time.
   - `employee_id` and `shift_id` can come from an upload. They are always written as text, so `=1+1` is not
     calculated. A character that an Excel file cannot contain is replaced with `�`.
   - The heading in row 1 stays visible while scrolling. An empty table is a sentence, as on the screen.

**Screen (`app.py`).** It shows items 1 to 6 and has a button that downloads item 7. Everything we write
on the screen is in Turkish. Streamlit's own texts, such as "Upload" and "1MB per file", have no language
setting and stay in English.
- The solver starts only when the button is pressed. The plan stays on the screen until other data is
  chosen; other clicks do not solve again.
- Penalties are shown as points without a currency: 100000 cents are 1.000 points.
- The wage saving has one decimal (0.2 % is written as %0,2). A saving that would be rounded to 0.0 is
  shown as "less than 0.1". Without a saving, a sentence says why there is no percentage.
- The % of fully covered hours has one decimal too. A whole number is written without it, as in %100.
- Every cell of the heatmap shows the people working and needed, for example `3/5`. Missing people make a
  cell orange, stronger for one, two and three or more, and add a ▼, so colour is never the only sign.
  Exactly enough is grey and too many is blue. An hour in which nobody is needed and nobody works stays
  empty, so it does not look covered. Pointing at a cell or tapping it shows the details.
- The colours were checked for colour-blind readers, on a light and on a dark page. On a dark page more
  missing people make a cell lighter, not darker, because dark colours would disappear there.
- Below the heatmap are the hourly table (without the empty hours) and the weekly hours of every employee
  next to their contract limits.
- The Excel button is below the summary. The file is made together with the plan, and a click only
  downloads it: the page does not run again.
- If the roster breaks a hard rule, the violations are listed. There is no heatmap, no number that comes
  from `coverage.py`, no comparison and no Excel file.
- An unexpected error gives one Turkish sentence; the details go to the terminal in English.

**Solver contract.** `model.py` takes the parsed inputs and `need_t`, solves with CP-SAT
(time limit from settings, fixed random seed for reproducibility) and returns the roster plus status.
It never returns a roster that `validate.py` rejects; the tests assert this on every dataset.

- **Costs** are returned in four separate numbers: wages and the three penalties.
- **Same input, same roster.** Many rosters can share the lowest cost, and a seed alone is not enough
  when several searches race each other. The solver therefore takes turns between a fixed number of
  searches (`interleave_search`). This is slower, but repeatable, unless the time limit stops it.
- **No roster in time.** If the time limit ends before any roster is found, `model.py` raises
  `NoRosterError`, which says to raise `time_limit_sec` or use fewer shift templates. It never returns
  an empty roster to hide this. The same error is raised if the solver refuses the model, for example
  because a penalty is far too large. `loader.py` stops such numbers earlier (section 3.6), so this message
  says that the problem is probably in the program and not in the files.

---

## 9. Baseline heuristic (`baseline.py`)

A greedy algorithm for comparison, deliberately simple. `build_baseline` takes the same inputs as
`solve` and returns the roster, the wages and the three penalties as separate numbers. It uses no
OR-Tools.

"Allowed" below means the assignment breaks no hard rule (C3, C4, C5, C6 maximum, C7).

**Step 1: place supervisors**
1. Walk through slots in time order; find the first slot with `need_t > 0` and no supervisor.
2. Among allowed options of supervisors covering that slot, pick the cheapest per hour that newly gets
   a supervisor; assign it. If there is no such option, leave the slot and go on.
3. Repeat until every such slot has a supervisor or has been left.

**Step 2: cover demand**
4. Walk through slots in time order; find the first slot with `short > 0`. Supervisors from step 1
   already count toward the headcount.
5. Among allowed (employee, template) options covering that slot, pick the cheapest per
   newly covered needed hour; assign it. If there is no such option, leave the slot and go on.
6. Repeat until no allowed assignment reduces the shortfall.

**Step 3: fill contract minimums**
7. Go through employees still below `min_hours`, in `employee_id` order. Give each the allowed shift
   that is cheapest per missing contract hour filled; repeat until the minimum is reached or no
   allowed shift is left.

**Ties.** In every step the lowest wage per useful hour wins. "Useful" is what the step counts: hours
that newly get a supervisor, newly covered needed hours, or missing contract hours filled. If options
are equal, the next line decides:
1. more useful hours
2. the person with the fewest hours so far
3. `employee_id`, then day, start hour and `shift_id`

So the same input always gives the same roster, also when the rows of the files are in another order.

**Why the person with the fewest hours.** Choosing by `employee_id` alone fills up one person after
another, and nobody is left for the end of the week. In `callcenter` that gave 56 missing staff-hours
instead of 0. A baseline that is weak because of a tie rule would make the solver look better than it is.

Without steps 1 and 3 the baseline would ignore supervisors and contracts, and the comparison would be
unfair.

**Why supervisors come first.** They also count as staff, so their hours are not wasted. When demand is
covered first, supervisors are added on top of full hours and cost extra wages. The price is that a
roster can have more missing staff-hours, as in `cafe_small`: 13 instead of 11.

The baseline may be worse or leave more shortfall; it is checked by the same validator.

---

## 10. Synthetic sample datasets (no real data)

Written by `data/make_datasets.py`. All values are fixed below, so nothing is random and no seed is
needed. Availability is full except where an exception is named.

Hand estimates below are for sanity only; exact numbers come from the code and tests.

### 10.1 `cafe_small`
- Mode `cafe`, open 07–19 daily, `p = 20`, `m = 2`, rest 11, OFF 2.
- Templates: `07–15` (8h), `11–19` (8h), `07–12` (5h), `14–19` (5h).
- Demand (customers/h). Weekdays: 07–09 → 30, 09–12 → 35, 12–14 → 60, 14–17 → 30, 17–19 → 25.
  Weekends: 07–10 → 30, 10–12 → 55, 12–15 → 80, 15–19 → 40. Closed hours 0.
  → need ≈ 26 staff-hours per weekday, 32 per weekend day, ≈ 194 per week.
- Staff (8): `S01–S03` supervisors (wage 2000, 24–40 h), `S04–S05` full-time (1500, 24–40 h),
  `S06–S08` part-time (1300, 1350, 1400; 8–20 h). Maximum capacity ≈ 260 h. 3 supervisors are needed because
  the open hours require ≈ 14 supervisor shifts a week and each person can work at most 5.
- Availability: mostly full days 07–19; `S06` only after 14:00 on weekdays (student).
- **Expectation:** full coverage, zero penalty. Tests solver optimum ≤ baseline.
- **Solver result (session 6):** as expected. Proven optimal, wages 3668 €, no shortfall of any kind.
- **Baseline result (session 9):** wages 3677 €, 13 missing staff-hours, 11 of them on Sunday.

### 10.2 `callcenter`
- Mode `callcenter`, open 24/7, AHT 300 s, SL 80/20, occupancy ≤ 85 %, shrinkage 30 %.
- Templates: `06–14`, `14–22`, `22–06`, `09–17`, `10–18` (8h each), `10–14`, `17–21` (4h each).
- Demand (calls/h). Weekdays: 00–06 → 10, 06–09 → 30, 09–17 → 60, 17–22 → 30, 22–24 → 10.
  Weekends: 00–08 → 10, 08–20 → 20, 20–24 → 10. **Monday ×1.3 for 06–22** (the spike).
  → need ≈ 200 staff-hours per weekday, ≈ 130 per weekend day, ≈ 1300 per week.
- Staff (40): `C01–C06` team leads (supervisors, wage 2400, 32–40 h), `A01–A24` full-time agents
  (1700, 32–40 h), `A25–A34` part-time agents (1600, 16–24 h). Maximum capacity 1440 h.
  Six leads are needed because 24/7 supervision is ≈ 21 eight-hour shifts and each lead works ≤ 5.
- Availability: mostly full (window 0–48); part-timers unavailable weekdays before 16:00.
- **Expectation:** tight but feasible; night shifts exercise the wrap-around rest rule.
- **Solver result (session 6):** as expected. Proven optimal, wages 23 272 €, no shortfall of any kind;
  1304 paid hours for a need of 1296.
- **Baseline result (session 9):** wages 23 680 €, no shortfall of any kind; 1328 paid hours. The solver's
  wages are 1.7 % lower.

### 10.3 `cafe_stress` (understaffed café, tests the soft path)
- `cafe_small` with demand × 1.25 (not rounded, so 37.5 customers is possible; the minimum crew `m = 2` stays) and only 6 staff: remove `S03`
  (a supervisor) and `S08`; `S02` is unavailable on Saturday and Sunday.
  → need ≈ 237 staff-hours vs capacity ≈ 200; only 2 supervisors (≤ 10 shifts) for 14 needed.
- **Expectation:** `short > 0`, `supshort > 0`, positive penalty cost, solver still returns a roster that
  passes the validator, with shortfalls concentrated in the lunch peaks.
- **Solver result (session 6):** proven optimal, wages 3330 €, 44 missing staff-hours, 16 hours without a
  supervisor. **Differs from the expectation:** 12:00 and 13:00 are the two worst hours (10 each), but
  together they are only 20 of the 44; 09:00–12:00 has 16. Every missing hour has the same penalty, so
  the model has no reason to prefer one hour over another.
- **Baseline result (session 9):** wages 2959 €, 81 missing staff-hours (69 of them on Saturday and
  Sunday), 24 hours without a supervisor. The solver pays 371 € more and closes 37 of the missing
  staff-hours, so this is not a saving (section 8).

---

## 11. Assumptions and decisions

**Assumptions (chosen by me, easy to change)**
- Overnight shifts allowed; the week is cyclic (Sunday night wraps to Monday).
- Shift length equals paid hours; breaks are not modeled.
- A "work day" is the day a shift starts; availability applies to the start day only, so a night
  shift's spill-over past midnight is not blocked by next-day unavailability.
- Supervisors count toward headcount.
- Money in integer cents.
- Max-consecutive-days rule left out: with ≥ 2 days off in a 7-day week it is implied.

**Decisions by the owner (session 4)**
1. `min_hours` is soft, with a penalty of 200 € per missing hour (C6, section 7).
2. No upper limit on staff per hour; over-staffing is only reported (C1, section 8).
3. An hour without a supervisor costs 300 €, less than a missing staff-hour at 1000 € (section 7).
4. The rest rule is 11 h in both modes. It stays a setting per dataset (C5, section 3.1).
5. The baseline also tries to fill contract minimums after covering demand (section 9).
6. Solver and baseline are compared on separate rows, not on one total (section 8).

**Decisions by the owner (session 5)**
7. A roster row whose `start`, `end` or `paid_hours` differs from the shift list fails V0 (section 6).
8. Rows that fail V0 are left out of the other checks; a duplicate counts once (section 6).

**Decisions by the owner (session 6)**
9. Reading the five input files and the checks of section 3.6 go into a separate small module,
   `shiftsolver/loader.py`, built as its own feature after `model.py`.
10. The same input gives the same roster, even though this makes the solver slower (section 8).
11. If time runs out before any roster is found, the solver gives a clear error (section 8).

**Decisions by the owner (session 7)**
12. The loader shows all problems together instead of stopping at the first one (section 3.6).
13. Two availability rows for the same person and day, or a window that ends before it starts, are
    errors. Without this check the person would silently get fewer hours (section 3.4).
14. An unknown name in `settings.json` gives a warning, not an error (section 3.6).
15. CSV files with `;` are not read automatically; the message explains the problem (section 3.6).
16. The errors and warnings of the loader are in Turkish. Names in the files, code and comments stay
    in English (section 3.6).

**Decisions by the owner (session 8)**
17. The baseline also tries to put a supervisor in every open hour, and does this before covering
    demand (section 9).
18. The wage % saving is shown when the solver's wages are lower and none of its shortfalls is higher
    than the baseline's. The old rule, equal shortfalls, would hide the saving when the solver
    is cheaper and also closes more gaps, as in `cafe_small` (section 8).

**Decisions by the owner (session 9)**
19. If two people cost the same in the baseline, the one with the fewest hours so far gets the shift
    (section 9).
20. The comparison of section 8 item 5 is its own small feature, built after `baseline.py` and before
    `app.py`. It does not go into `app.py`, which is UI only.

**Decisions by the owner (session 10)**
21. A roster that breaks a hard rule is not compared; `compare.py` gives an error (section 8).
22. The % saving is not rounded in `compare.py`. How many decimals to show is decided with `app.py`
    (section 8).

**Decisions by the owner (session 11)**
23. Everything a user can see on the screen is in Turkish; messages that only concern a developer stay in
    English. So the violations of `validate.py` and the `NoRosterError` of `model.py` are in Turkish. The
    other errors of `requirements.py`, `model.py`, `validate.py`, `baseline.py` and `compare.py` cannot
    reach the screen and stay in English (section 8).
24. Streamlit, Plotly and openpyxl are approved as dependencies. Each one is installed and pinned when it
    is first used: Streamlit now, Plotly with the heatmap, openpyxl with the Excel export.
25. The first version of the screen offers the sample datasets and also file upload (section 3.7).
26. The wage saving is shown with one decimal (section 8).
27. The solver runs for at most 60 seconds on the screen, whatever `settings.json` says (section 3.7).
28. An upload has at most 60 people and 12 shift templates (section 3.7).

**Decisions by the owner (session 12)**
29. Every number in the input files has an upper limit, generous for a real café or call center. The
    limits are in the tables of sections 3.1 to 3.5; section 3.6 says why they exist.
30. The busiest hour of a call center may have at most 500 calls in progress at once (section 3.6).

**Decisions by the owner (session 13)**
31. "Total cost" is not shown. Wages and penalties stay separate numbers, because a sum such as 52130 for
    `cafe_stress` (3330 € of wages and 48800 points) would look like money to pay (section 8).
32. An hour is fully covered if it needs at least one person and nobody is missing. A missing supervisor
    does not lower this %, because those hours have their own number (section 8).
33. The heatmap looks like a calendar with the numbers in its cells. Shortfalls are orange and have a ▼
    (section 8).
34. If a roster breaks a hard rule, the heatmap and the coverage numbers are not shown either, like the
    comparison in decision 21 (section 8).

**Decisions by the owner (session 14)**
35. The Excel file has four sheets. The weekly hours of every employee are not in the summary but on a sheet
    of their own, so they are easy to sort (section 8).
36. In the Excel file a name that looks like a formula stays plain text, and a character that Excel does not
    accept is replaced with `�` (section 8).
37. The message for a model that the solver refuses says that the problem is probably in the program and not
    in the files, because `loader.py` already stops numbers that are too large (section 8).

**Decisions by the owner (session 15)**
38. The app is not deployed for now. It runs on the user's own computer. A deployment to Streamlit Community
    Cloud may come later; the open questions about it are in `PROGRESS.md` (session 15).
39. `README.md` is in English, like the code and this document, and says that the app itself is in Turkish.
