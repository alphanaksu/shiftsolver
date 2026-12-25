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

## Session 11 — Screen
- Done: app.py, the first version of the Streamlit screen. The visitor picks one of the three samples or uploads their own five files, presses one button, and sees the solver status and time, wages and the three penalties, the roster with day names, the validator report, and the comparison with the baseline.
- Done: the messages that can reach the screen are now in Turkish, together with their tests: the rule violations of validate.py and the "no roster" errors of model.py. The latter have their own type, `NoRosterError`, so the screen never shows an English error by accident.
- Done: Streamlit installed and pinned (`streamlit==1.69.0`). Plotly and openpyxl are approved, but not installed yet.
- 50 new tests, 361 in total, all passing. The page was also checked in a real browser: a sample, uploaded files, damaged files and the width of a phone. The smoke test ran for the first time: the app starts without errors.
- The numbers on the screen are the same as in session 10: wage saving 0.2 % for cafe_small, 1.7 % for callcenter, not shown for cafe_stress.
- Also checked once, not part of the repo: 44 deliberate bugs in app.py, model.py and validate.py were all caught by the tests.
- Measured for the upload limits, on the owner's Mac: the largest allowed upload (60 people, 12 shift templates) was solved to a proven optimum in 31 seconds with 0.5 GB of memory. Without a limit, 40 people with 100 templates took 1 GB and 8 seconds, although the time limit was 1 second.
- Decided:
  - Messages a user can see are in Turkish, developer-only messages stay in English.
  - The first version has the samples and also file upload.
  - The wage saving is shown with one decimal.
  - On the screen the solver runs for at most 60 seconds, and an upload has at most 60 people and 12 shift templates.
- Limits:
  - Streamlit's own texts, such as "Upload" and "1MB per file", have no language setting and stay in English.
  - Absurdly large numbers in the files (for example 10^300 calls per hour) can keep `load` busy without end, because the Erlang C calculation counts up one agent at a time. The upload limits do not cover this. Fix it in loader.py before the app is public.
- Note: inside the Claude Code sandbox the app cannot open a local port ("Operation not permitted"). The preview tool of the Claude app can start it.
- Next: commit, push and merge this branch. Then the hourly coverage table with its KPIs and the Plotly heatmap, then the Excel export, then the deployment with a README.
- Open questions before the deployment:
  - Is the memory of the free Streamlit server enough for the largest upload (0.5 GB for one visitor)?
  - Streamlit sends usage statistics to its makers by default (`browser.gatherUsageStats`). Should the public app switch this off?

## Session 12 — Number limits
- Done: every number in the input files has an upper limit in shiftsolver/loader.py, so an absurd value gives a clear Turkish message at once. This closes the limit about absurdly large numbers of session 11.
- Done: in a call center the busiest hour is checked too. 10000 calls and 3600 seconds are each allowed, but together they took 38 seconds with the strictest targets. The slowest week that is still allowed takes about 0.6 seconds.
- Also fixed, found while planning: a tiny `customers_per_staff_hour` (10^-310) and a whole number with more than 4300 digits in settings.json gave a technical error.
- 25 new tests. One case of the screen tests is gone, because the loader now stops that number before the solver sees it. 385 in total, all passing. No new dependency; loader.py is the only module that changed.
- Results: the three samples give the same numbers as in session 11. All 10 cases that were measured for this fix are refused in less than 0.01 seconds.
- Also checked once, not part of the repo: about 12500 random datasets with extreme values gave no technical error, and the solver gave a normal result for the 99 that were passed on to it. 48 deliberate bugs in loader.py were all caught by the tests. In a real browser, an upload with three absurd numbers showed the three messages together.
- Decided:
  - The limits in SPEC sections 3.1 to 3.3, generous for a real cafe or call center.
  - At most 500 calls in progress at once in the busiest hour, for example 6000 calls of 5 minutes.
- Note: the sentence for unexpected errors in app.py still says that a very large number can be the cause. The loader now stops those numbers, so change the sentence when app.py is edited next.
- Next: commit, push and merge this branch. Then, as planned in session 11, the hourly coverage table with its KPIs and the Plotly heatmap, then the Excel export, then the deployment with a README.
- Open questions before the deployment: the two of session 11 (memory of the free server, usage statistics).

## Session 13 — Coverage table and heatmap
- Done: shiftsolver/coverage.py counts, for each of the 168 hours, the people needed, working, missing and too many, and the supervisors. From these rows come the numbers for the week: missing staff-hours, over-staffed hours, % of required hours fully covered, and hours per employee. It returns plain rows and numbers, so the Excel export can use the same ones.
- Done: app.py shows the week as a table like a calendar (Plotly heatmap), three new numbers in the summary, a list of all open hours, and the weekly hours of every employee next to their contract limits.
- Done: the sentence for unexpected errors no longer blames a very large number (left over from session 12).
- Done: Plotly installed and pinned (`plotly==7.3.0`). The other modules did not change.
- 48 new tests, 433 in total, all passing. The app starts without errors. The page was also checked in a real browser: the three samples in the light and dark theme and at the width of a phone, and an uploaded call center with too few people.
- Results (solver). The missing staff-hours are the same as in session 10. The other two numbers may differ on another computer, because several rosters can be equally good; the tests check how the numbers fit together instead:

  | Dataset | Required hours fully covered | Missing staff-hours | Over-staffed hours |
  |---|---|---|---|
  | cafe_small | 84 of 84 (100 %) | 0 | 25 |
  | callcenter | 168 of 168 (100 %) | 0 | 8 |
  | cafe_stress | 48 of 84 (57.1 %) | 44 | 7 |

- Also checked once, not part of the repo: of 57 deliberate bugs in coverage.py and app.py the tests caught 56. The last one only moves the labels of the colour key a little; every cell keeps its colour. The colours of the heatmap were measured for three kinds of colour blindness, in the light and dark theme.
- Decided:
  - "Total cost" is not shown. Wages and penalties stay separate numbers, because their sum would look like money to pay. SPEC section 8 is corrected.
  - An hour is fully covered if it needs at least one person and nobody is missing. A missing supervisor does not change this.
  - The heatmap looks like a calendar: days across, hours down, and the numbers in the cells.
  - If a roster breaks a hard rule, the heatmap and its numbers are not shown either.
- Limits:
  - After switching between the light and dark theme, the heatmap changes its colours with the next click. Until then it stays readable.
  - On a phone the hourly list must be scrolled sideways to see the supervisors. Tapping a cell of the heatmap shows them too.
- Note: one message of model.py, for a model that the solver refuses, still says that a very large number can be the cause. The loader stops those numbers since session 12, so change the message when model.py is edited next.
- Next: commit, push and merge this branch. Then the Excel export, then the deployment with a README.
- Open questions before the deployment: the two of session 11 (memory of the free server, usage statistics).

## Session 14 — Excel export
- Done: shiftsolver/export.py puts the finished plan into one `.xlsx` file with four sheets: `Özet` (summary, penalties and comparison), `Haftalık plan` (roster), `Saat saat` (hourly coverage) and `Kişiler` (weekly hours of every employee). It calculates nothing itself.
- Done: app.py has a button "Excel olarak indir" below the summary. It is only there with a finished plan that breaks no hard rule. A click only downloads the file; neither the page nor the solver runs again.
- Done: the day names and the table rows moved from app.py to export.py, so the screen and the file use the same ones.
- Done: the message of model.py for a model that the solver refuses no longer blames a very large number (left over from session 12).
- Done: openpyxl installed and pinned (`openpyxl==3.1.5`). It brings one small package of its own, et_xmlfile. No other package changed.
- 57 new tests, 490 in total, all passing. The app starts without errors. In a real browser the file of cafe_stress was downloaded with the button: except for the solve time, every cell was the same as in a file that was made separately.
- Also checked once, not part of the repo: the tests caught all 48 deliberate bugs in export.py and app.py (one of them only after adding a check). A file with strange names (`=1+1`, `#N/A`, invisible characters, an emoji, 300 letters) opened in the preview of macOS.
- Decided:
  - Four sheets instead of three: the weekly hours of every employee have their own sheet.
  - A name that looks like a formula stays plain text. A character that Excel does not accept is replaced with `�`.
  - The new message of model.py says that the problem is probably in the program and not in the files.
- Not checked: the file in Microsoft Excel itself. It was read with openpyxl and opened in the preview of macOS.
- Limits:
  - Clock times such as 07:00 are text, as on the screen, so Excel cannot subtract them. The paid hours are numbers.
  - Day names are text too, so sorting by day follows the alphabet and starts with Cuma.
  - openpyxl uses a temporary file for each sheet while it works and deletes it right away; a test checks that nothing is left.
- Next: commit, push and merge this branch. Then the deployment to Streamlit Community Cloud with a README.
- Open questions before the deployment: the two of session 11 (memory of the free server, usage statistics).

## Session 15 — README
- Done: README.md explains the project: what it does, what it can do, the results of the three samples, how to start it, how it works and its limits. Two pictures of the real app are in docs/images/ (55 and 97 KB), both of `cafe_stress`.
- Done: CLAUDE.md said that the app is deployed, and SPEC section 3.7 spoke of "the public server". Both now say that it is not deployed.
- The results in the README were calculated again with the current code. They are the same as in session 10.
- Checked in a fresh copy from GitHub with a new virtual environment: the install commands work, the app starts and makes a plan, and all 490 tests pass (run in three parts at the same time). No code and no dependency changed.
- Found while checking: at the very first start Streamlit asks for an email address in the terminal and waits. The README says to leave it empty.
- Python 3.11 is the oldest version that the pinned Streamlit accepts. Only 3.14 was tested.
- Decided:
  - The README is in English and says that the app itself is in Turkish.
  - The deployment is put off for now; it may come later (SPEC section 11, decision 38).
- Not checked: the start commands on Linux, and how the README looks on GitHub itself.
- Next: commit, push and merge this branch. After that nothing is planned.
- Open questions, only if the deployment comes back:
  - Is the memory of the free Streamlit server enough for the largest upload (0.5 GB for one visitor)?
  - Should the public app switch off Streamlit's usage statistics (`browser.gatherUsageStats`)?
