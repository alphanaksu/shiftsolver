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
- Next: commit, push and merge this branch. Then, in a new session and branch, generate the 3 sample datasets in data/ (SPEC section 10).
- Note: inside the Claude Code sandbox, pip needs `--use-deprecated=legacy-certs` and access to pypi.org and files.pythonhosted.org.
- Limit: cafes must open and close on the same day; hours such as 18:00-02:00 give an error.
