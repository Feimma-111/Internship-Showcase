# Internship Showcase

Shows off your internship-search wins, gives each posting an honest read on
whether you have a real shot, and flags the applications that have ghosted
you. It reads your resume, imports Simplify's CSV export, and uses your own
local AI (Ollama on your PC, or this Mac when the PC is off). Nothing goes to
a cloud service.

**How it avoids made-up answers.** Every number (scores, rates, day counts)
is computed in Python. The AI only reads text (your resume, a job posting)
and writes descriptions of facts it's handed. Whatever it claims is checked
before it's used: a skill only counts if your resume mentions it, a GPA
cutoff only if the posting states it, and any sentence quoting a number that
isn't in the facts is dropped.

Same stack as Finance Tracker: Python/FastAPI over SQLite, a React +
TypeScript frontend, pinned dependencies, and tests.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/showcase-dark.png">
  <img alt="The Showcase page: headline numbers (applications sent, heard back, moved forward, interviews, offers) and a wall of wins grouped by the furthest stage each application reached" src="docs/screenshots/showcase-light.png">
</picture>

<sub>Screenshots use made-up demo data: a fictional student and fictional companies.</sub>

## Pages

### Showcase

Your headline numbers, a wall of wins (the furthest each application got, so
an interview that ended in a rejection still counts), the funnel,
week-by-week outcomes, which kinds of roles answer you, and an AI-written
brag sheet you can copy into LinkedIn. **Print / save as PDF** gives a clean
one-pager.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/showcase-charts-dark.png">
  <img alt="Week-by-week chart of applications by outcome, the funnel from applied to offer, the AI-written brag sheet, and the share of each kind of role that moved forward" src="docs/screenshots/showcase-charts-light.png">
</picture>

### Odds check

Paste a posting and get a verdict (see [How the verdict works](#how-the-verdict-works)),
the hard requirements, a score breakdown, which skills you show and which
you're missing, your own track record with similar roles, and an honest
write-up with next steps.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/odds-dark.png">
  <img alt="An odds check: a Competitive verdict with a fit score of 75 out of 100, three hard requirements met, the honest read with points for and against, the score breakdown, and the required and preferred skills marked as shown or missing" src="docs/screenshots/odds-light.png">
</picture>

### Ghosted

Applications with no reply for 30 days, or silent for 21 days after an
assessment or interview. Also shows the share of your applications that
never got any answer, and how long companies actually take to answer *you*,
with a suggested cutoff based on that.

Each ghosted company gets its own card that says what to do, why, and the
next steps:

- **Follow up once** when someone there already knows you: you're stalled
  after an assessment, screen or interview, you're in another process with
  them (ask that recruiter), or they've answered you before. It comes with a
  ready message to copy. Press **I followed up** and it's hidden for 10 days;
  no answer by then means let it go.
- **Give it a little longer** when your own reply times say answers still
  arrive this late, or you followed up less than 10 days ago.
- **Let it go** after two months of silence, after an unanswered follow-up,
  or when you've never talked to anyone there.
- **Let it go, reapply next season** when you got to a recruiter screen or
  further with them, so they've seen you as a real candidate.

The advice comes from fixed rules over your own data (no AI), so it's the
same each time you look. Mark the ones to let go as ghosted in one click, or
"still hopeful" to wait two more weeks.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/ghosted-dark.png">
  <img alt="The Ghosted page: how many applications look ghosted, the share never answered, the typical reply time, a count of what to do (follow up, reapply next season, let go), and a card for each ghosted company with its advice, the reasons, next steps and buttons" src="docs/screenshots/ghosted-light.png">
</picture>

### Applications, Resume, Settings

- **Applications.** Import Simplify's *Export CSV* (columns are guessed and
  you can correct them), add applications by hand, update statuses, and see
  each application's history. Re-importing a newer export only moves statuses
  forward or closes them. It never duplicates and never undoes progress you
  recorded here.
- **Resume.** Upload a PDF, Word or text resume. Check what was read, fix
  anything wrong, and answer what a resume can't say (visa sponsorship).
- **Settings.** AI address and model, ghost cutoffs, light/dark.

## How the verdict works

1. **Hard requirements:** graduation window, GPA cutoff, visa sponsorship,
   degree level. Failing one usually means an automatic rejection, so it makes
   the verdict **Long shot** whatever else is true.
2. **Fit score** out of 100 with fixed weights: required skills 45,
   preferred skills 10, experience 25, education 20. Experience counts
   internships most (10 each, up to 2), then research/jobs/leadership
   (5 each, up to 2), then projects (2.5 each, up to 4).
3. **Band:** Strong shot 75+, Competitive 60+, Reach 45+, otherwise Long shot.
   At a *very selective* company (big tech, quant firms, top banks, top AI labs)
   the band drops one step. At a *selective* one it drops a step unless the
   score is 85+. The company is guessed from its name; change it on any check.
4. **Track record:** how often roles like this, and this company, have
   answered you before. Shown beside the verdict; it doesn't change the score.

It's a consistent, explainable read of fit, not a probability. Nobody outside
the company knows the real odds.

## Run it

Double-click **Internship Showcase.command** in Finder. It starts the server
at http://127.0.0.1:8100 (Finance Tracker keeps 8000) and opens your browser.
Close the Terminal window to stop it.

One-time setup, from the project folder (Python 3.15, like Finance Tracker):

```bash
python3 -m venv .venv
```

```bash
.venv/bin/python -m pip install -r requirements.txt
```

```bash
cd frontend && npm install && npm run build && cd ..
```

Your data lives in `~/Library/Application Support/Internship Showcase/showcase.db`,
outside the project, so deleting or re-cloning the project can't touch it.
Set `SHOWCASE_DB` to use a different file (handy for a demo).

### The local AI

The app expects Ollama on your PC, reached over Tailscale, set up the same
way as Finance Tracker's analyst. In **Settings → Local AI** enter
`http://100.x.y.z:11434`. When the PC is off, the app uses Ollama on this Mac
if it has one; you'll see "Mac · PC off" in the top bar. Everything also works
with the AI off, using built-in rules that are less thorough.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -t .
```

100 tests, using a made-up student's resume, posting and Simplify-style CSV
(`tests/support.py`):

- `test_core.py`: statuses and dates, skill matching, resume reading, the
  odds score and verdict, CSV import and re-import, ghost detection.
- `test_behavior.py`: PDF resumes (built by hand in the test), editing
  history, messy CSVs (semicolons, BOM, US dates, unknown statuses, next
  season's re-application), ghost thresholds and reply timing, role families,
  profile-dependent verdicts, sponsorship and graduation wording, and the API
  edge cases.
- `test_ai.py`: the AI paths against a fake Ollama server
  (`tests/fake_ollama.py`): request shape, retry for older models, PC → Mac
  fallback, the status cache, and that invented skills, highlights and numbers
  are dropped.
- `test_advice.py`: what the Ghosted page tells you to do about each
  application (follow up, wait, let go, reapply), the follow-up message,
  matching the same company under different names, "I followed up", and
  upgrading a database made before follow-ups were tracked.
- `test_api.py`: the web API end to end with the AI off.

## Code

```
main.py                   starts the server (port 8100)
showcase/
  api.py                  web API + serves the built site
  store.py                SQLite: applications, status history, resume, checks
  models.py               statuses, stage order, date parsing
  resume.py               PDF/DOCX/TXT text, rule-based reading, AI merge
  skills.py               ~150 skills with aliases and implied skills
  odds.py                 requirements, hard gates, score, verdict, facts for the AI
  insights.py             showcase numbers, funnel, ghosts, reply timing, what to do per ghost
  importer.py             Simplify/CSV import
  ai.py                   Ollama client, PC → Mac fallback, prompts, number check
frontend/src/
  pages/                  Showcase, Applications, Ghosted, Odds, Resume, Settings
  components/             application panel, CSV import, shared UI
tests/
docs/screenshots/         README images (light and dark), from made-up demo data
```
