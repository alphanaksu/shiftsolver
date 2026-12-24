# Progress — Claude updates this at the end of every session.

## Session 1 — Specification
- Done: interviewed owner (10 questions), wrote docs/SPEC.md (inputs, outputs, constraints C1–C7 in words + math, objective, 3 sample datasets).
- Next: feature 1 = shiftsolver/requirements.py (café formula + Erlang C) with tests using the worked example (120 calls/h -> N*=14 -> need 20). Then generate the 3 datasets in data/.
- Open questions (also in SPEC section 11): min_hours hard or soft? cap on staff per hour? supervisor penalty size? rest rule per mode?
- Open question, baseline (SPEC section 9): the greedy method stops once demand is covered, so it can leave people below their `min_hours` (rule C6) and fail validator check V6. Decide how to fix this before building `baseline.py`.
- Open question, comparison: when comparing the solver with the baseline, show wages and missing staff-hours separately, because the €1,000 penalties can make the savings look misleading.

## Session 2 — Staffing calculator
- Done: shiftsolver/requirements.py (cafe formula, Erlang C, whole-week function) with 48 passing tests; Python 3.14 in `.venv`; requirements.txt (pytest only), pytest.ini, .gitignore; new teaching and language rules in CLAUDE.md.
- Not checked: the app smoke test, because app.py does not exist yet.
- Merged to main as pull request 2. The follow-up, the 3 sample datasets, is session 3 below.
- Note: inside the Claude Code sandbox, pip needs `--use-deprecated=legacy-certs` and access to pypi.org and files.pythonhosted.org.
- Limit: cafes must open and close on the same day; hours such as 18:00-02:00 give an error.

## Session 3 — Sample datasets
- Done: data/make_datasets.py writes data/cafe_small, data/callcenter and data/cafe_stress (5 files each); 34 new tests, 82 in total, all passing.
- Weekly need, computed with `staff_requirements`: cafe_small 194, callcenter 1296, cafe_stress 237 staff-hours (all match the SPEC).
- Decided: part-time cafe wages are 1300, 1350 and 1400 cents; cafe_stress demand is not rounded (37.5 customers is fine); nothing is random, so there is no seed.
- Not checked: the app smoke test, because app.py does not exist yet. Whether a full roster exists for each dataset is unknown until the solver is built.
- Next: commit, push and merge this branch. Then answer the open questions from session 1, because the validator, solver and baseline depend on them.

## Session 4 — Open questions answered
- Done: the owner decided all open questions from session 1; docs/SPEC.md updated (sections 1–3, 5–9 and 11). No code changed, so tests were not run.
- Decided:
  - `min_hours` is soft: 200 EUR penalty per hour below the minimum. `max_hours` stays hard.
  - No upper limit on staff per hour; over-staffing is only reported.
  - An hour without a supervisor costs 300 EUR (was 1000). A missing staff-hour stays at 1000 EUR.
  - Rest rule is 11 h in both modes.
  - Baseline: after covering demand, it also tries to fill contract minimums.
  - Comparison: wages and each kind of shortfall on separate rows; % saving for wages only, and only when the shortfalls are equal.
- Known mismatch: data/make_datasets.py still writes `penalty_sup_cents = 100000` and has no `penalty_min_hours_cents`.
- Next: (1) small fix: set `penalty_sup_cents = 30000`, add `penalty_min_hours_cents = 20000`, regenerate the datasets, run the tests. (2) Next feature: shiftsolver/validate.py, so the solver has a referee from day one.
- Open question: the baseline ignores the supervisor rule (C2). Should it also try to put a supervisor in every open hour? Decide before building baseline.py (SPEC section 11).

## Session 5 — Validator
- Done: small fix in its own commit: `penalty_sup_cents = 30000`, `penalty_min_hours_cents = 20000`, datasets regenerated (only the `settings.json` files changed).
- Done: shiftsolver/validate.py checks a roster against V0–V7 without any solver code; 32 new tests, 114 in total, all passing.
- Also checked once, not part of the repo: 9000 random rosters gave the same result as the SPEC formulas; 21 deliberate bugs in validate.py were all caught by the tests.
- Decided:
  - A roster row whose `start`, `end` or `paid_hours` differs from the shift list fails V0.
  - `day` outside 0–6 also fails V0. Rows that fail V0 are left out of the other checks; a duplicate counts once.
- `end` of a night shift is written as 30 for 06:00 the next day, as in availability.csv.
- Not checked: the app smoke test, because app.py does not exist yet.
- Next: commit, push and merge this branch. Then the solver, shiftsolver/model.py (needs OR-Tools, a new dependency to approve).
- Open question before model.py: which file reads the CSVs and does the input checks of SPEC section 3.6?
- Open question before baseline.py: should the baseline also try to put a supervisor in every open hour? (SPEC section 11)

## Session 6 — Solver
- Done: shiftsolver/model.py finds the cheapest roster with CP-SAT (C1–C7, wages and three penalties reported separately); 32 new tests, 146 in total, all passing in about 11 seconds.
- Done: OR-Tools installed and pinned (`ortools==9.15.6755`, works with Python 3.14). It also brings numpy and pandas.
- Results, all proven optimal and accepted by validate.py:
  - cafe_small: 3668 EUR wages, no shortfall, 1.3 s.
  - callcenter: 23272 EUR wages, no shortfall, 2.0 s (it did not reach the time limit).
  - cafe_stress: 3330 EUR wages, 44 missing staff-hours, 16 hours without a supervisor, 1.2 s.
- Differs from the SPEC: in cafe_stress the shortfalls are not concentrated in the lunch peaks (12:00 and 13:00 have 20 of the 44). Data and tests were not changed; the result is noted in SPEC section 10.3.
- Also checked once, not part of the repo: 18211 tiny random problems gave the same lowest cost as trying every possible roster; 23 deliberate bugs in model.py were all caught by the tests (2 of them only after adding tests).
- Decided:
  - Files are read and checked in a separate module, `shiftsolver/loader.py`, as its own feature.
  - The same input gives the same roster (slower search mode). If the time limit stops the search, rosters may still differ.
  - No roster found in time gives a clear error.
- Until the loader exists, tests/test_model.py reads the datasets with a small helper, `read_inputs`.
- Not checked: the app smoke test, because app.py does not exist yet.
- Next: commit, push and merge this branch. Then shiftsolver/loader.py (SPEC section 3.6).
- Open question before baseline.py: should the baseline also try to put a supervisor in every open hour? (SPEC section 11)

## Session 7 — Loader
- Done: shiftsolver/loader.py reads a dataset folder, checks it and returns `(inputs, warnings)`; 91 new tests, 237 in total, all passing in about 10 seconds. No new dependency.
- Done: tests/test_model.py uses the loader; the helper `read_inputs` is gone. requirements.py, model.py and validate.py did not change.
- Results: all three datasets load without errors, and the solver gives the same wages and shortfalls as in session 6. Only cafe_stress warns (200 hours of capacity, 237 needed).
- Also checked once, not part of the repo: 55000 randomly damaged files. One crashed the loader (a number with 400 digits); fixed and tested, then no crash in the last 25000. Of 34 deliberate bugs in loader.py the tests caught 33; a test was added for the last one.
- Decided:
  - All problems are shown together, with the file and the row number that Excel shows.
  - Two availability rows for one person and day, or a window that ends before it starts, are errors.
  - An unknown setting name only gives a warning. Files with `;` get a clear message but are not read.
  - The loader's errors and warnings are in Turkish. File, column and setting names, code and comments stay in English.
- Limit: a decimal comma (`37,5`) is noticed by the extra value it creates. If the file has an extra named column after `volume`, the 5 lands there and is not noticed.
- Not checked: the app smoke test, because app.py does not exist yet.
- Next: commit, push and merge this branch. Then shiftsolver/baseline.py (SPEC section 9).
- Open question before app.py: the messages of requirements.py, model.py and validate.py are in English. How should they be shown on a Turkish screen? (SPEC section 11)
- Open question before baseline.py: should the baseline also try to put a supervisor in every open hour? (SPEC section 11)

## Session 8 — Baseline recipe
- Done: the owner answered the open question about the baseline; docs/SPEC.md sections 8, 9 and 11 updated. No code changed, so tests were not run.
- Decided:
  - The baseline has three steps: place supervisors, cover demand, fill contract minimums.
  - The wage % saving is shown when the solver's wages are lower and none of its shortfalls is higher than the baseline's (before: only when the shortfalls were equal).
- Tried once with a throwaway draft, not part of the repo. All rosters passed validate.py; nobody was below their contract minimum. The final baseline.py may differ a little, for example in how it breaks ties.

  | Dataset | Order | Wages (EUR) | Missing staff-hours | Hours without supervisor |
  |---|---|---|---|---|
  | cafe_small | supervisors first (chosen) | 3637 | 22 | 8 |
  | cafe_small | demand first | 4060 | 8 | 8 |
  | callcenter | supervisors first (chosen) | 24272 | 56 | 0 |
  | callcenter | demand first | 24800 | 68 | 24 |
  | cafe_stress | supervisors first (chosen) | 2959 | 81 | 24 |
  | cafe_stress | demand first | 3156 | 86 | 24 |

- Next: build shiftsolver/baseline.py on this branch (`feature/baseline`).
- Open question before app.py: how to show the English messages of requirements.py, model.py and validate.py on a Turkish screen? (SPEC section 11)

## Session 9 — Baseline
- Done: shiftsolver/baseline.py builds a roster in the three steps of SPEC section 9, without a solver; 50 new tests, 287 in total, all passing. No new dependency; the other modules did not change.
- Results, all accepted by validate.py; nobody is below their contract minimum:

  | Dataset | Method | Wages (EUR) | Missing staff-hours | Hours without supervisor |
  |---|---|---|---|---|
  | cafe_small | baseline | 3677 | 13 | 0 |
  | cafe_small | solver | 3668 | 0 | 0 |
  | callcenter | baseline | 23680 | 0 | 0 |
  | callcenter | solver | 23272 | 0 | 0 |
  | cafe_stress | baseline | 2959 | 81 | 24 |
  | cafe_stress | solver | 3330 | 44 | 16 |

- What this means: in callcenter the solver saves 1.7 % wages. In cafe_small wages are almost equal (0.2 % lower), but the solver closes 13 gaps. In cafe_stress it pays 371 EUR more and closes 37 gaps, so that is not a saving.
- Differs from the draft of session 8 in cafe_small and callcenter, only because of the new tie rule. With ties broken by `employee_id` the numbers of the draft come out exactly.
- The order of the steps, measured again with the final code. "Supervisors first" is still better in two of the three datasets:

  | Dataset | Order | Wages (EUR) | Missing staff-hours | Hours without supervisor |
  |---|---|---|---|---|
  | cafe_small | supervisors first (chosen) | 3677 | 13 | 0 |
  | cafe_small | demand first | 4000 | 11 | 12 |
  | callcenter | supervisors first (chosen) | 23680 | 0 | 0 |
  | callcenter | demand first | 24768 | 48 | 16 |
  | cafe_stress | supervisors first (chosen) | 2959 | 81 | 24 |
  | cafe_stress | demand first | 3216 | 78 | 20 |

- Corrected at the owner's request: the reason given for decision 18 in SPEC section 11 and the same claim in the session 8 note of LEARNING.md. With the final baseline the old rule would apply to callcenter, where both rosters have no shortfall. The decision itself did not change.
- Also checked once, not part of the repo: 11331 random small problems were accepted by validate.py and gave the same roster as a separately written draft. Of 43 deliberate bugs in baseline.py the tests caught 42 (3 of them only after adding tests); the last one, the order of people in step 3, cannot change the roster.
- Decided:
  - If two people cost the same, the one with the fewest hours so far gets the shift.
  - The comparison of SPEC section 8 item 5 is the next feature, in its own module.
- Not checked: the app smoke test, because app.py does not exist yet.
- Next: commit, push and merge this branch. Then a small comparison module (separate rows, and the rule for showing the wage % saving). After that app.py.
- Open question before app.py: how to show the English messages of requirements.py, model.py and validate.py on a Turkish screen? (SPEC section 11)

## Session 10 — Comparison
- Done: shiftsolver/compare.py puts the solver's roster next to the baseline's: wages, missing staff-hours, hours without a supervisor and hours below contract minimum, each as its own number. 24 new tests, 311 in total, all passing. No new dependency; the other modules did not change.
- `compare(baseline, solution, **inputs)` takes the two finished results, so nothing is solved twice. `wage_saving_percent` is a number, or `None` when there is no saving to show.
- Results, the same as in session 9; nobody is below their contract minimum:

  | Dataset | Baseline: wages (EUR) / missing staff-hours / hours without supervisor | Solver: the same | Wage saving |
  |---|---|---|---|
  | cafe_small | 3677 / 13 / 0 | 3668 / 0 / 0 | 0.2 % |
  | callcenter | 23680 / 0 / 0 | 23272 / 0 / 0 | 1.7 % |
  | cafe_stress | 2959 / 81 / 24 | 3330 / 44 / 16 | not shown, the solver pays more |

- Also checked once, not part of the repo: 22 deliberate bugs in compare.py were all caught by the tests.
- Decided:
  - Shortfalls are counted by validate.py for both rosters. A roster that breaks a hard rule gives an error and is not compared.
  - The saving is not rounded in compare.py; the number of decimals is decided with app.py.
- Not checked: the app smoke test, because app.py does not exist yet.
- Next: commit, push and merge this branch. Then app.py, the Streamlit screen.
- Open questions before app.py:
  - How to show the English messages of requirements.py, model.py, validate.py and now compare.py on a Turkish screen? (SPEC section 11)
  - New dependencies to approve: Streamlit and Plotly, and openpyxl for the Excel export.
