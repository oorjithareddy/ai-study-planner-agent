# Dogear: AI Personal Study Planner Agent

[![tests](https://github.com/oorjithareddy/ai-study-planner-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/oorjithareddy/ai-study-planner-agent/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.12%2B-2536c7)
![License: MIT](https://img.shields.io/badge/license-MIT-e23b54)

**A study planner that changes when your week does.** A LangGraph agent watches what you finish, miss and score, remembers how you work, and rebuilds your timetable around it. You approve each change.

Built with **Python, Flask, LangGraph, the Gemini API and MySQL**. It runs on your own computer.

![Today: the day as a ruled diary page, with sessions marked in highlighter and a note from the agent](docs/screenshots/today.png)

**Contents:** [Highlights](#highlights) · [Tour](#tour) · [How the agent works](#how-the-agent-works) · [Results](#results) · [Run it](#run-it) · [Tests](#tests) · [Project structure](#project-structure) · [Limits](#limits)

## Highlights

- **An agent that checks itself.** It drafts a timetable, runs a separate check on it, and loops back to make a compromise when the work does not fit.
- **The model never writes the timetable.** Plain, tested Python does. Gemini reads syllabuses, writes quizzes and notes, and runs the coach.
- **Memory that does something.** "I can't study after 9pm" becomes a rule the scheduler obeys. The agent also learns your real pace and the hours you tend to skip, and shows its evidence.
- **You stay in control.** Every new plan shows what would move and why. Sessions you place by hand stay put.
- **Nothing hidden.** You can open any past run and step through the graph node by node.
- **Measured, with the weak spots included.** A simulation compares the agent with simpler methods. See [Results](#results).
- **Works without an API key.** Every Gemini call has a rule-based fallback.

## Tour

> The screenshots use the built-in sample semester and were taken without a Gemini key, so the notes and coach replies shown come from the built-in rules.

### The agent replans, then asks

Press **Replan** and watch each step finish. Nothing moves until you review the changes and accept them.

| Running | Reviewing |
| --- | --- |
| ![The agent's steps appearing one by one](docs/screenshots/replanning.png) | ![The changes, the reason, and the memories used](docs/screenshots/review.png) |

### Coach

Tell it what changed in plain words. It saves the rule, runs the planning agent and offers the new plan. Each reply lists the tools it used.

![Coach: a day off is saved to memory and the plan is rebuilt](docs/screenshots/coach.png)

### Plan

A week view you can drag sessions around. A folded corner means the topic is due for review. Exports to any calendar app as an `.ics` file.

![Week view](docs/screenshots/plan.png)

### How it decides

The real agent graph, lit up with the path a run took. Pick a step to see what it found.

![Agent graph with one run selected](docs/screenshots/agent.png)

### Memory

Everything the agent believes about you, split into what you told it and what it noticed. Pin what matters and remove what is wrong. A removed pattern is not learned again.

![Memory page](docs/screenshots/memory.png)

### Subjects

Paste a syllabus or upload a PDF to get topics with time, difficulty and order.

| Notebooks | Topics |
| --- | --- |
| ![Subjects as brown-paper covered notebooks](docs/screenshots/subjects.png) | ![Topics with progress and the next session](docs/screenshots/topics.png) |

### Focus and practice

The page fills with highlighter as a session goes on. Quiz scores change what you are taught next, and flashcards come back when you are about to forget them.

| Focus | Practice |
| --- | --- |
| ![Focus timer](docs/screenshots/focus.png) | ![Practice page](docs/screenshots/practice.png) |

| Quiz | Flashcards |
| --- | --- |
| ![Quiz question](docs/screenshots/quiz.png) | ![Flashcard turned over](docs/screenshots/flashcards.png) |

### Progress

Exam readiness now and on exam day, minutes a day, the hours that work for you, and how your confidence compares with your quiz scores.

![Progress page](docs/screenshots/progress.png)

### Setup, dark mode and phone

| Setup | Dark mode |
| --- | --- |
| ![Setup](docs/screenshots/setup.png) | ![Dark mode](docs/screenshots/dark.png) |

![Phone layout: plan, coach, progress and flashcards](docs/screenshots/mobile.png)

## How the agent works

There are two LangGraph graphs.

### The planner

```mermaid
flowchart LR
    observe[Look at progress] --> recall[Recall memory] --> decide{Is a change needed?}
    decide -- no --> stop([Keep the plan])
    decide -- yes --> prioritise[Rank subjects] --> schedule[Draft timetable] --> check{Check it}
    check -- does not fit --> adjust[Compromise] --> schedule
    check -- fits, or out of tries --> explain[Write a note] --> save([Ask you])
```

| Step | What it does |
| --- | --- |
| `observe` | Marks missed sessions and collects low quiz scores and sessions that ran long |
| `recall` | Refreshes patterns from the last six weeks, then turns memories into planner settings |
| `decide` | Stops here if the current plan still fits |
| `prioritise` | Compares the work left with the free time before each exam |
| `schedule` | Gives each free slot to the topic that needs it most, and adds spaced reviews |
| `check` | Tests the draft for clashes, exam dates, free time and topic order |
| `adjust` | Uses more free time or shortens easier topics, then drafts again (three drafts at most) |
| `explain` | Gemini writes two or three sentences using only facts from the run |
| `save` | Stores the plan as a proposal with the list of changes |

**How a topic earns a slot.** Its score multiplies exam urgency, the gap between current and target mastery, difficulty, subject importance and anything you asked to focus on. Prerequisites must come first, long runs of one subject are discouraged, and hard topics go to your best hours.

**How forgetting works.** Mastery fades along an exponential curve. Each good review slows the fade, so gaps between reviews grow.

### The coach

```mermaid
flowchart LR
    load[Load chat and memory] --> think{Think}
    think -- needs a tool --> act[Use tools] --> think
    think -- ready --> save([Reply])
```

It has seven tools: read the timetable, read progress, save a preference, keep time free, replan, move a session, and explain a session. It stops after five rounds of tools.

### Memory

Each memory is a sentence for people and an optional rule for the planner:

```json
{ "text": "I can't study after 9pm on weekdays",
  "effect": { "type": "avoid", "start": 1260, "end": 1440, "weekdays": [0, 1, 2, 3, 4] } }
```

What you say outranks what the agent notices. A pattern needs a minimum number of sessions behind it before it counts, and hours you usually skip are only left free when there is time to spare.

## Results

200 simulated students, each with habits the planner cannot see: a real pace for each subject, hours they skip, long sessions they give up on, and days lost. Four methods face the same students and the same luck.

| Method | Ready on exam day | Work done before exams |
| --- | ---: | ---: |
| Fixed plan, never changed | 43.1% | 40.4% |
| Catching up on missed work in order | 40.3% | 85.9% |
| Replanning nightly, no memory | 66.6% | 84.7% |
| **Replanning nightly with memory** | **66.7%** | **86.0%** |

![Lab page: one dot for each simulated student](docs/screenshots/lab.png)

**What this shows**

- **Against a fixed plan**, the agent wins on both. Readiness rises from 43.1% to 66.7%, and work done from 40.4% to 86.0%.
- **Against a disciplined student who just catches up**, it finishes about the same amount of work. The gain is in readiness, because the agent schedules reviews.
- **Memory on its own adds little here**: about 1 point of work done and no clear gain in readiness.

The students are simulated, and they forget along the same curve the planner uses to time reviews, so readiness is a friendly test for the agent. Gemini plays no part in it.

Reproduce it with `python -m simulation.simulate`, or run a new set of students on the Lab page.

## Run it

You need Python 3.12 or newer, and either Docker or your own MySQL 8.

### 1. Install

```bash
git clone https://github.com/oorjithareddy/ai-study-planner-agent.git
cd ai-study-planner-agent
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
```

### 2. Add a Gemini key

Put it in `.env` as `GEMINI_API_KEY`. You can get a free one from [Google AI Studio](https://aistudio.google.com/apikey). You can skip this and add it later.

### 3. Start MySQL

```bash
docker compose up -d db
```

Or use your own MySQL:

```sql
CREATE DATABASE study_planner CHARACTER SET utf8mb4;
CREATE USER 'planner'@'localhost' IDENTIFIED BY 'planner';
GRANT ALL ON study_planner.* TO 'planner'@'localhost';
```

No MySQL yet? Remove the `DATABASE_URL` line from `.env` and the app uses a local SQLite file.

### 4. Start the app

```bash
python run.py
```

Open http://127.0.0.1:5000. Tables are created on the first run. Choose **Look around with sample data** to see every page filled in.

### Settings

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | none | Turns on Gemini |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Main model |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | Used when the main model fails |
| `DATABASE_URL` | local SQLite file | MySQL connection. `.env.example` has the one for Docker |
| `FLASK_PORT` | `5000` | Port |
| `MAX_UPLOAD_MB` | `10` | Largest syllabus file |

### What changes without a Gemini key

| Feature | With a key | Without |
| --- | --- | --- |
| Timetable, memory, progress | Same | Same |
| Coach | Open conversation, can teach topics | Common requests only |
| Syllabus import | Judges time and difficulty | Splits by lines and commas, with rough times |
| Quizzes and flashcards | Any topic, at your level | Saved questions for 9 sample topics, plus cards you write |
| Agent's note | Written by Gemini | Written from a template |

## Tests

```bash
python -m pytest
```

They need no API key. They cover the scheduler (300 randomly generated semesters checked against the planning rules), both graphs, every page and the main endpoints. The app and agent tests also run on MySQL in CI.

To run them on your own MySQL, set `TEST_DATABASE_URL` to a **separate** database. The tests delete everything in it.

## Project structure

```
app/
  planner/core.py         Scheduling, checking, forgetting curve
  planner/reflect.py      Finds patterns in past sessions, turns memories into rules
  agent/planner_graph.py  The replanning graph
  agent/coach_graph.py    The coach and its tools
  agent/rules.py          The coach without a model
  agent/llm.py            Gemini calls, with a fallback model
  services/               Data access, syllabus import, quizzes, cards, sample data
  routes/                 Pages and JSON endpoints
  models.py               Database tables (SQLAlchemy)
  templates/, static/     Interface in plain CSS and JavaScript, with no build step
simulation/               Simulated students and saved results
tests/
```

**Design.** The look comes from an Indian student's desk: brown-paper covered notebooks with name labels, ruled diary pages, ballpoint pen and highlighters. A folded corner always means one thing, that a topic is due for review.

## Limits

- One student per install. There are no accounts, and the app listens only on your computer.
- Topic times without a Gemini key are rough guesses. Correct them after an import.
- Quizzes written by Gemini can be wrong. Check any answer that looks off.
- With a key set, topics, coach messages and memories are sent to Google when the agent runs. Google may use free-tier data to improve its products.

## Credits

Fonts: [Anek Latin](https://github.com/EkType/Anek) by Ek Type and Kalam by Indian Type Foundry, both under the SIL Open Font License. Icons: [Lucide](https://lucide.dev), ISC License.

## License

[MIT](LICENSE)
