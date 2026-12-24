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
