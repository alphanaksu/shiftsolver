# ShiftSolver

ShiftSolver plans a week of shifts. You give it the demand for every hour and the times when each
person can work. It finds the cheapest weekly roster that follows the labor rules and covers the
demand as well as the available staff allows.

- **Cafe mode:** the demand is customers per hour.
- **Call center mode:** the demand is calls per hour. The Erlang C formula turns it into the number of
  agents needed to answer most calls quickly.

The app itself is in Turkish. The code and the specification are in English.

![Week table of an understaffed cafe, with days across and hours down. Each cell shows people working and people needed, such as 2/3. Hours with missing people are orange and carry a down arrow: 36 of the 84 open hours.](docs/images/heatmap.png)

*An understaffed cafe (sample `cafe_stress`). Each cell shows people working / people needed: orange
means someone is missing, grey is exactly enough and blue is more than enough.*

## What it can do

- **Find the cheapest roster** with the CP-SAT solver of Google OR-Tools, and say whether it is proven
  to be the best one.
- **Check every roster** with a separate checker that does not use the solver's code.
- **Compare** the result with a simple method that fills the gaps one by one and never goes back.
- **Show the week** as a heatmap, with lists of all open hours and of the weekly hours per person.
- **Read your own data:** five small files, checked before solving, with clear messages about mistakes.
- **Export** the finished plan to Excel.

<img src="docs/images/summary.png" width="600" alt="Top of the app: a choice of three samples or own files, a button that makes the plan, and a summary with wages of 3,330 euros, penalty points, 57.1 % of hours fully covered and 44 missing staff-hours.">

## Results for the three samples

One missing staff-hour means that one person is missing for one hour.

| Sample | Method | Wages | Missing staff-hours | Hours without a supervisor |
|---|---|---:|---:|---:|
| Small cafe, 8 people (`cafe_small`) | Simple | €3,677 | 13 | 0 |
| | Solver | €3,668 | 0 | 0 |
| Call center, 40 people (`callcenter`) | Simple | €23,680 | 0 | 0 |
| | Solver | €23,272 | 0 | 0 |
| Understaffed cafe, 6 people (`cafe_stress`) | Simple | €2,959 | 81 | 24 |
| | Solver | €3,330 | 44 | 16 |

The wage saving is small: 0.2 % in the small cafe and 1.7 % in the call center. The bigger gain is in
closing gaps. In the understaffed cafe the solver pays €371 more and closes 37 of the 81 missing
staff-hours, so there is no saving to show. Six people cannot cover that week completely: it needs 237
staff-hours, and together they may work at most 200.

## Getting started

You need Python 3.11 or newer. The project was tested with Python 3.14 on macOS. The commands below are
for macOS and Linux.

Install:

```bash
git clone https://github.com/alphanaksu/shiftsolver.git
cd shiftsolver
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Start the app, which opens in your browser:

```bash
streamlit run app.py
```

The first time, Streamlit may ask for an email address in the terminal. Leave it empty and press Enter.

Choose one of the samples and press **Planı hazırla** ("Prepare the plan"). Press `Ctrl+C` in the
terminal to stop the app.

Run the tests:

```bash
pytest -q
```

To plan your own week, copy the five files of a sample such as [`data/cafe_small`](data/cafe_small),
change them and upload them under **Kendi dosyalarım** ("My own files"). The
[specification](docs/SPEC.md#3-inputs) explains every column and setting.

## How it works

1. [`loader.py`](shiftsolver/loader.py) reads the five files and checks them.
   [`requirements.py`](shiftsolver/requirements.py) turns the demand into the staff needed per hour.
2. [`model.py`](shiftsolver/model.py) finds the roster. Some rules can never be broken: availability, one
   shift per day, rest between shifts, maximum weekly hours and days off. Missing staff, a missing
   supervisor and hours below a contract minimum are allowed, but cost penalty points.
3. [`validate.py`](shiftsolver/validate.py) checks the finished roster against all rules again.
4. [`baseline.py`](shiftsolver/baseline.py) builds the simple roster and
   [`compare.py`](shiftsolver/compare.py) puts the two side by side.
5. [`coverage.py`](shiftsolver/coverage.py) counts the week hour by hour,
   [`export.py`](shiftsolver/export.py) writes the Excel file and [`app.py`](app.py) shows everything.

The full model, with every rule in words and in math, is in [docs/SPEC.md](docs/SPEC.md).

## Limits

- This is a learning project, not a finished product.
- All sample data is synthetic. Do not upload real personal data; use made-up names such as `S01`.
- It plans one week that repeats. Breaks inside shifts are not modelled.
- On the screen, your own data can have at most 60 people and 12 kinds of shifts, and the solver stops
  after 60 seconds at the latest.
