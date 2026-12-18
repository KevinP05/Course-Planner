# CSUF CS Course Planner (CPSC 481)

**Team:** Kevin Perez, Kanji Oyama

A web app that builds a semester-by-semester class plan for CSUF Computer Science students.
An LLM writes a first plan, a rule checker makes sure it follows every degree rule, and a
search algorithm (simulated annealing) balances the workload across semesters.

## How to run

Needs Python 3.10 or newer.

```bash
pip install -r requirements.txt
python app.py                 # opens http://127.0.0.1:5000
```

**Optional LLM:** create a file named `.env` next to `app.py` with your NRP token:

```
LLM_API_KEY=your-token-here
```

Without a token, the app still works and uses the simple greedy planner instead.
The `.env` file is not included in this submission and should never be shared.

Other commands:

```bash
python -m pytest -q           # runs the 33 tests (no internet needed)
python evaluate.py            # compares the planners -> results/eval_results.csv
python evaluate.py --llm      # also tests the LLM prompts (needs the token)
```

## Layout of the code

```
CPSC481-Course-Planner/
├── app.py               Starts the website (Flask server)
├── evaluate.py          Runs the experiments for the report
├── requirements.txt     Python packages to install
├── .env.example         Example settings file for the LLM token
├── .gitignore           Files git should ignore (like .env)
├── conftest.py          Empty file that helps pytest find the code
│
├── planner/             All the AI and planning logic
│   ├── __init__.py
│   ├── student.py
│   ├── catalog.py
│   ├── prompts.py
│   ├── llm.py
│   ├── validator.py
│   ├── baseline.py
│   ├── optimizer.py
│   ├── pipeline.py
│   └── audit.py
│
├── data/                Class and degree data (we wrote these)
│   ├── catalog.json
│   ├── requirements.json
│   └── profiles.json
│
├── templates/
│   └── index.html       The web page
├── static/
│   ├── app.js           Front-end code (form, buttons, drawing the plan)
│   └── style.css        Colors and layout of the page
│
└── tests/
    ├── test_planner.py
    ├── test_audit.py
    └── fixtures/
        └── sample_audit.txt
```

## What each file does

### Top level

| File | What it does |
| --- | --- |
| `app.py` | The web server. It shows the page and has three endpoints: `/api/catalog` (list of classes), `/api/plan` (make a plan) and `/api/audit` (read a degree-audit PDF). |
| `evaluate.py` | Runs every planner on the 6 sample students and prints a results table. This is where the numbers in our report come from. |
| `requirements.txt` | The Python packages the project needs: Flask, requests, pypdf and pytest. |
| `.env.example` | Shows the format of the `.env` file that holds the LLM token. |

### `planner/` (the main code)

| File | What it does |
| --- | --- |
| `student.py` | Stores a student's info (concentration, completed classes, start term, unit limits, work hours) and builds the list of semesters they can use. |
| `catalog.py` | Loads the class and requirement data. Answers questions like "what are this class's prerequisites?" and "which requirements are still missing?" |
| `prompts.py` | Writes the text we send to the LLM: the detailed prompt, the basic prompt (for comparison), the "fix these errors" prompt and the "explain this plan" prompt. |
| `llm.py` | Sends prompts to the NRP LLM server, reads the token from `.env` and pulls the JSON plan out of the LLM's reply. |
| `validator.py` | The rule checker. Finds every problem in a plan: missing prerequisites, wrong semester, too many units, repeated classes, missing requirements. |
| `baseline.py` | A simple greedy planner. It fills each semester with classes that are ready, longest prerequisite chain first. Used as a backup and for comparison. |
| `optimizer.py` | Balances the workload. Gives each plan a cost score, then improves it by moving or swapping classes with simulated annealing or hill climbing. |
| `pipeline.py` | Runs everything in order: LLM draft → check → ask the LLM to fix it (up to 3 times) → greedy backup if needed → optimize → final check → explain. |
| `audit.py` | Reads a Titan Degree Audit PDF and finds the student's completed classes and next semester. The PDF is only kept in memory, never saved. |

### `data/`

| File | What it does |
| --- | --- |
| `catalog.json` | The 60 classes: units, difficulty (1–5), type, which semesters they are offered and prerequisites. |
| `requirements.json` | The degree requirements: core, math, science, GE, the 4 concentrations, their electives and the 120-unit total. |
| `profiles.json` | 6 sample students used for testing (freshman, working student, transfer, failed a class, switched concentration, AI/ML). |

### Web page (`templates/` and `static/`)

| File | What it does |
| --- | --- |
| `templates/index.html` | The page layout: the student form, the PDF upload button and the area where the plan appears. |
| `static/app.js` | Sends the form to the server and draws the returned plan as one card per semester. |
| `static/style.css` | How the page looks. |

### `tests/`

| File | What it does |
| --- | --- |
| `test_planner.py` | Tests the rule checker, the greedy planner, both search algorithms and the LLM fix-up loop (using a fake LLM, so no internet is needed). |
| `test_audit.py` | Tests reading a degree audit. |
| `fixtures/sample_audit.txt` | A made-up degree audit used by `test_audit.py`. It is not a real student's audit. |

## How a request flows

1. The student fills in the form on the web page (`static/app.js`), which sends it to `/api/plan` in `app.py`.
2. `pipeline.py` asks the LLM for a plan (`prompts.py`, `llm.py`).
3. `validator.py` checks it. Any errors go back to the LLM to fix, up to 3 times. If it still fails, `baseline.py` makes the plan instead.
4. `optimizer.py` moves classes around to balance the workload, keeping the plan valid.
5. The plan is checked one last time and sent back to the page, which shows it.

## Data sources

We wrote all files in `data/` ourselves. Class codes and the degree structure come from a Fall 2023
Titan Degree Audit and the CSUF CS department's 2026-27 AI/ML roadmap. Prerequisites, semesters offered
and difficulty scores are our own estimates.

- CSUF University Catalog: https://catalog.fullerton.edu
- NRP Managed LLMs: https://nationalresearchplatform.org/documentation/userdocs/ai/llm-managed
