# Internship Showcase

A local web app for running an internship search. It keeps track of your
applications and:

- **shows off what's gone well:** the interviews, final rounds and offers you
  earned, even ones that ended in a rejection;
- **gives each posting an honest read** on whether you have a real shot, and
  explains why;
- **spots applications that have gone silent** and tells you what to do about
  each one: follow up, wait, or let it go, with a reminder when you next open
  the app;
- **keeps up with [Simplify](https://simplify.jobs)** by importing each export
  you save, with no extra steps;
- **watches for new listings** every few hours and sends the ones that match
  your filters to your phone (optional);
- **lets you chat with an AI that knows your search,** to plan your next
  steps or draft a message.

Everything runs on your own computer. The AI is optional: it's an
[Ollama](https://ollama.com) model running on your computer or another
machine you own, so nothing is sent to a cloud service. Without it, the app
still works, using built-in rules.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/showcase-dark.png">
  <img alt="The app in its own Mac window, on the Showcase page: headline numbers (applications sent, heard back, moved forward, interviews, offers) and a wall of wins grouped by the furthest stage each application reached" src="docs/screenshots/showcase-light.png">
</picture>

<sub>Screenshots show the [Mac app window](#run); the website looks the same in a browser. They use made-up demo data: a fictional student and fictional companies.</sub>

**Contents:** [Getting started](#getting-started) ·
[Using the app](#using-the-app) ·
[Watching for new listings](#watching-for-new-listings) · [How it works](#how-it-works) ·
[Project layout](#project-layout) · [Tests](#tests)

## Getting started

### What you need

- **Python 3.15** (what it's tested on) for the server.
- **Node.js** to build the website once.
- **Ollama** (optional) for the AI features. See [Adding the AI](#adding-the-ai).

### Install

From the project folder:

```bash
python3.15 -m venv .venv
```

```bash
.venv/bin/python -m pip install -r requirements.txt
```

```bash
cd frontend && npm ci && npm run build && cd ..
```

Every Python package is pinned in `requirements.txt`, including the packages
those packages depend on, so a fresh install gets exactly the tested versions.
On Windows, use `py -3.15 -m venv .venv` for the first command, and
`.venv\Scripts\python` instead of `.venv/bin/python` everywhere.

### Run

```bash
.venv/bin/python main.py --open
```

The app is served at **http://127.0.0.1:8100**, only to your own computer.
`--open` opens it in your browser, and `--port` picks a different port.

On a Mac there are two shortcuts:

- Double-click **Internship Showcase.command** in Finder. It runs the same
  server in a Terminal window; close the window to stop it.
- Or build an app with its own window, no browser around it:

  ```bash
  .venv/bin/python -m pip install -r requirements-mac.txt
  deploy/make-mac-app.sh
  ```

  This makes **Internship Showcase.app** in the project folder. Drag it to the
  Dock. Links to job postings open in your browser. Closing the window or
  quitting stops the server. The server's output goes to
  `~/Library/Logs/Internship Showcase.log`. Without `requirements-mac.txt`, the
  same script makes an app that opens your browser instead. Building the
  window needs Apple's command line tools (`xcode-select --install`), which you
  have if `git` works. Run the script again after moving the project folder or
  updating Python.

  macOS asks before an app may read your Downloads folder (for Simplify
  exports), or Documents if the project is kept there. It may ask again after
  you rebuild the app.

`main.py --window` opens the same window from Terminal.

### Install it from a browser

**Mac, Safari:** with the server running, open <http://127.0.0.1:8100> and
choose File, then Add to Dock. This gives you a window but not a server, so
start the server first each time.

**Android:** the website has what Chrome needs to install it as an app: open it
on the phone, then menu, then Add to Home screen, then Install (in Samsung
Internet: menu, then Add page to, then Home screen). This isn't usable yet.
Android only installs from an `https://` address, and the server answers only
the computer it runs on ([why](#keeping-other-websites-out)), so it first needs
a way to be reached safely from your phone.

### Where your data is kept

All your data is in a single SQLite file in your user's app-data folder,
outside the project, so deleting or re-cloning the project can't touch it:

| System  | Location |
|---------|----------|
| macOS   | `~/Library/Application Support/Internship Showcase/showcase.db` |
| Linux   | `~/.local/share/internship-showcase/showcase.db` |
| Windows | `%APPDATA%\Internship Showcase\showcase.db` |

Set `SHOWCASE_DB` to use another file, for example to try the app with demo
data without touching your own.

### Backups

The app copies the database into a `backups` folder beside it:

- **once a day**, the first time you use it that day (the newest 30 are kept);
- **before upgrading** a database made by an older version (the newest 10 are
  kept). If that copy can't be made, the upgrade doesn't happen.

Each copy is checked for damage before it counts. On macOS and Linux, only your
user can read the database and its backups. They're on the same disk as the
original, so they won't help if the disk fails.

To make a copy now and list them all:

```bash
.venv/bin/python -m showcase.backup
```

To put one back, use its path from that list. Your current data is copied
first, so this can be undone the same way:

```bash
.venv/bin/python -m showcase.backup --restore "<path to the backup>"
```

### Adding the AI

1. Install [Ollama](https://ollama.com) and download a model:

   ```bash
   ollama pull qwen3:14b
   ```

   Any chat model works. Larger ones read resumes and postings more
   accurately.
2. In the app, open **Settings → Local AI**. The default address,
   `http://127.0.0.1:11434`, is Ollama on the same computer. Click **Test
   connection**.

To run the model on a more powerful machine, such as a desktop with a GPU,
use that machine's address instead:

1. On the desktop, set `OLLAMA_HOST` to an address your laptop can reach, for
   example its address on your home network or on [Tailscale](https://tailscale.com).
2. Restart Ollama there.
3. Enter `http://<that address>:11434` in Settings.

Leave the fallback option in Settings turned on, and the app uses Ollama on
your laptop, if it has it, whenever the desktop is asleep. The top bar always
shows which model is answering and where.

## Using the app

A good order the first time:

1. Upload your resume.
2. Import or add your applications.
3. Run an odds check on a posting you're considering.

### Resume

Upload a PDF, Word or plain-text resume. The app reads out:

- your school, major, degree, graduation date and GPA;
- your skills;
- your internships, other roles and projects.

You can check what it read and correct anything it got wrong. You can also
answer questions a resume can't, such as whether you'll need visa
sponsorship.

### Applications

- **Add applications.** Add them one at a time, or import a CSV. The importer
  reads [Simplify](https://simplify.jobs)'s *Export CSV* or any spreadsheet
  with a company and a role column. It guesses which column is which, and you
  can correct its guesses before importing.
- **Re-import safely.** Importing a newer export never creates duplicates and
  never undoes progress you recorded in the app.
- **Simplify exports import themselves.** In Simplify's Job Tracker, choose
  *Export CSV*. The app watches your Downloads folder, and imports the newest
  export (a file named like `Simplify_Tracked_Jobs_2026-12-01.csv`) when it
  opens and every minute while it's open. You can turn this off or watch a
  different folder in Settings. On a Mac, the first time, macOS may ask
  whether the app can read your Downloads folder: allow it.
- **Open in Simplify.** Applications imported from Simplify get two buttons:
  **Open in Simplify** for the job's page on Simplify, and **Open posting** for
  the company's own page.
- **Three views.** *Pipeline* is a board: drag a card to another column to
  change its status. *Table* lists everything, with the status editable in
  place. *Timeline* shows what happened week by week, under what's coming up.
- **Undo.** Every status change can be undone for a few seconds, which puts the
  application back exactly as it was. Dropping a card on *Closed* marks it
  rejected.
- **Filter.** By stage, by country or US state (read from each location), or by
  searching.
- **Deadlines.** Give an application its next deadline, with a time if there is
  one. The soonest show at the top with the time left.
- **Pick up where you left off.** The page, view and filters come back the next
  time you open the app in the same browser.
- **Keyboard.** `⌘K` (`Ctrl K`) finds any application, page or action, and `/`
  goes to search. On the board, the arrow keys move between cards, `Shift` with
  the left or right arrow changes a card's column, and `Enter` opens it.
- **Track each one.** Open an application to see:
  - its status history (applied → online assessment → screen → interview →
    final round → offer);
  - your notes;
  - the people you know at that company, such as a coffee chat, a recruiter
    or a referral.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/applications-dark.png">
  <img alt="The Applications page: the funnel from applied to offer, the next four deadlines with the time left, filters by stage and place, and the pipeline board with columns for Saved, Applied, OA, Interview, Offer and Closed" src="docs/screenshots/applications-light.png">
</picture>

### Showcase

Shows:

- your headline numbers;
- a wall of wins, grouped by the furthest stage each application reached;
- the funnel from applied to offer;
- week-by-week outcomes;
- which kinds of roles answer you most.

The AI can also write a short brag sheet you can paste into LinkedIn or a
cover letter. **Print / save as PDF** gives you a clean one-page version.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/showcase-charts-dark.png">
  <img alt="Week-by-week chart of applications by outcome, the funnel from applied to offer, the AI-written brag sheet, and the share of each kind of role that moved forward" src="docs/screenshots/showcase-charts-light.png">
</picture>

### Odds check

Paste a link to the posting and press **Get posting**, or paste the posting
itself. Links work from Simplify, Greenhouse, Lever, Ashby and most careers
pages. Workday and some other sites build their pages in the browser, so for
those, paste the description. Starting a check from an application with a
saved link fills in the posting by itself.

The app reads the posting and shows:

- a verdict: Strong shot, Competitive, Reach or Long shot;
- any hard requirements you might miss;
- a breakdown of your fit score;
- which required and preferred skills your resume shows, and which are missing;
- how often similar roles have answered you before.

Then you get an honest write-up of the verdict, with next steps, written by
the AI when it's on. [How the verdict works](#how-the-verdict-works) explains
the scoring.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/odds-dark.png">
  <img alt="An odds check: a Competitive verdict with a fit score of 75 out of 100, three hard requirements met, the honest read with points for and against, the score breakdown, and the required and preferred skills marked as shown or missing" src="docs/screenshots/odds-light.png">
</picture>

### Ghosted

Lists the applications that have gone silent. It also shows:

- the share of your applications that never got any answer;
- how long companies actually take to answer you.

Each silent application gets a card with a verdict (**Follow up once**,
**Give it a little longer**, **Let it go**, or **Let it go, reapply next
season**), the reasons, and the next steps. When a follow-up makes sense, the
card includes a message you can copy, written to the person you know there if
there is one.

On each card you can:

- press **I followed up** to hide it while you wait for a reply;
- mark it as ghosted;
- snooze it as *still hopeful* for two more weeks;
- add someone you know at the company, which can change the advice.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/ghosted-dark.png">
  <img alt="The Ghosted page: how many applications look ghosted, the share never answered, the typical reply time, a count of what to do (follow up, reapply next season, let go), and a card for each ghosted company with its advice, the reasons, next steps and buttons" src="docs/screenshots/ghosted-light.png">
</picture>

### Reminders when you open the app

You might only check the app once in a while, so when you open it, a pop-up
lists what you haven't seen yet:

- an export it just imported from Simplify, and what changed;
- applications to follow up on;
- ones it's time to let go, or reapply to next season.

**Got it** hides those until the advice changes, for example when a follow-up
goes unanswered for 10 days. **Remind me next time** leaves them for your next
visit.

### Ask AI

A chat with your model that already knows your search. Try questions like:

- "Which applications should I follow up on this week?"
- "Where am I getting the most traction?"
- "Help me write a thank-you note after an interview."

Answers appear as they're written, and chats are saved so you can come back
to them. A small model can still get details wrong, such as a role's exact
title, so check names before you send anything it drafts.

### Settings

- the AI's address and model;
- whether to import Simplify exports by themselves, and from which folder;
- how many days of silence count as ghosted (30 by default) or stalled (21
  by default, for applications past the first stage);
- light or dark mode.

## Watching for new listings

An optional, separate script checks
[Simplify's public internship list](https://github.com/SimplifyJobs/Summer2027-Internships)
every few hours and sends new matches to your phone. It suits a Raspberry Pi
or any computer that stays on. It needs only Python 3.9+, with nothing to
install.

On the computer that has the app's database, it leaves out listings you've
already applied to, matching them by Simplify's job ID, or by company and
title. On another computer, such as a Pi, there's no database to read, so it
can't do that.

1. Install the [ntfy](https://ntfy.sh) app on your phone. It's free and needs
   no account.
2. On the Pi, get the project and turn the watcher on:

   ```bash
   git clone https://github.com/Feimma-111/Internship-Showcase.git
   ```

   ```bash
   cd Internship-Showcase && deploy/pi-watcher.sh
   ```

   It checks every 3 hours. Use `HOURS=6 deploy/pi-watcher.sh` for a different
   pace, or `deploy/pi-watcher.sh remove` to stop.
3. In the ntfy app, subscribe to the topic it prints. Anyone who knows a topic
   can read it, so it's a long random name. Only public listings are sent.

The filters are in `watch.json`, in the same folder as the app's database (on a
Pi, `~/.local/share/internship-showcase/`):

| Setting | What it does |
|---|---|
| `roles`, `skip` | words a title must have, and words that rule it out |
| `terms` | seasons, such as `Summer 2027` |
| `include_unlisted_terms` | also send listings that don't say their season |
| `degree` | `Bachelor's`, `Master's`, `PhD`, or empty for any |
| `us_only` | leave out jobs with no US location |
| `favorite_places` | listed first, starred, and sent with a sound, such as `["Seattle", "Remote"]` |

To see what your filters match without sending anything:

```bash
python3 -m showcase.watch --dry-run
```

The first check sends only the 10 newest matches. After that you get each new
listing once, in one notification per check (more if there are over 10). If
checks fail for about a day, it tells you.

## How it works

```mermaid
flowchart LR
  B["Browser<br/>React + TypeScript"] -- "JSON over /api" --> S["FastAPI server<br/>127.0.0.1:8100"]
  S --> DB[("SQLite<br/>showcase.db")]
  S -- "reads and writes text" --> O["Ollama<br/>configured address"]
  S -. "if that one is off" .-> L["Ollama<br/>on this computer"]
```

- **Server:** a FastAPI app (`showcase/api.py`) handles the JSON API under
  `/api` and also serves the built website, so there's one process and one
  port.
- **Logic:** the work happens in plain Python modules: `odds.py`,
  `insights.py`, `resume.py`, `importer.py` and `chat.py`. They're pure
  functions over dicts, so tests can call them directly with a fixed date.
- **Storage:** one SQLite file, opened per request.
- **AI:** the server is the only part that talks to the AI.

### Python does the math; the AI only reads and writes

A small local model will happily invent a GPA cutoff or a statistic. So the
app never asks it to calculate anything. Every score, rate and day count is
computed in Python, and the AI does three kinds of jobs, each with its own
safeguard.

1. **Reading text into fields** (a resume, a job posting). The model answers
   in a fixed JSON shape, using Ollama's structured output (`format` plus a
   JSON schema). A rule-based reader always runs too (`resume.read_rules`,
   `odds.read_rules`), and the model's answer is merged in only where the
   source text backs it up:
   - a skill counts only if your resume actually mentions it;
   - a GPA cutoff counts only if that number appears in the posting.

   Skills are matched in `skills.py`: about 150 skills, the different ways
   each gets written, and the skills each implies (a Django project shows
   Python). The same resume and posting always give the same answer.
2. **Writing from facts** (the verdict summary, the brag sheet). The model is
   handed a block of facts computed in Python and asked to describe them.
   `ai.checked` drops any point that quotes a number that isn't in those
   facts. For the verdict summary, if nothing survives or the AI is off, a
   template written from the same facts is used instead. The brag sheet
   needs the AI. It's saved, and marked out of date once your numbers change.
3. **Chatting** (Ask AI). `chat.facts` builds a plain-text summary for the
   model:
   - your profile and headline numbers;
   - every open application;
   - the Ghosted advice;
   - the people you know;
   - recent odds checks.

   The model gets this summary with each question, along with as much of the
   recent conversation as fits. A free-form answer can't be filtered point by
   point, so `chat.unverified` lists any number in the answer that isn't in
   the facts or in your question, treating `$120k` and `120,000`, or 21 days and
   3 weeks, as the same. The app shows those under the answer, as
   numbers to double-check.

Connecting to the model is handled in `ai.connect`. It tries the configured
address first, then (if allowed) Ollama on this computer, and remembers the
result for 20 seconds so a machine that's switched off costs one short wait,
not one per request. Requests turn Ollama's "thinking" mode off, since
reading and describing don't need it and it's several times slower. For
older models that don't accept that setting, the request is retried without
it.

### How the verdict works

`odds.py` gives the same verdict every time for the same resume and posting.

1. **Hard requirements:** graduation window, GPA cutoff, visa sponsorship and
   degree level. Missing one usually means an automatic rejection, so it
   makes the verdict **Long shot** whatever else is true.
2. **Fit score** out of 100, with fixed weights:

   | Part | Points |
   |------|--------|
   | Required skills | 45 |
   | Preferred skills | 10 |
   | Experience | 25 |
   | Education | 20 |

   Experience counts internships most (10 points each, up to 2), then
   research, jobs and leadership roles (5 each, up to 2), then projects (2.5
   each, up to 4).
3. **Band:** Strong shot at 75+, Competitive at 60+, Reach at 45+, otherwise
   Long shot. The company's selectivity can lower the band:
   - at a *very selective* company (big tech, quant firms, top banks, top AI
     labs), the band drops one step;
   - at a *selective* company, it drops one step unless the score is 85+.

   Selectivity is guessed from the company's name, and you can change it on
   any check.
4. **Track record:** how often roles like this one, and this company, have
   answered you before. It's shown beside the verdict but doesn't change the
   score.

It's a consistent, explainable read of fit, not a probability. Nobody outside
the company knows the real odds.

### How ghosting is detected, and the advice

`insights.ghost_state` looks at each open application. It counts the days
since anything last happened: since you applied, or since the last status
change.

| Where the application is | "Going quiet" at | Flagged at |
|---|---|---|
| Applied, no answer yet | half the limit (at least 7 days) | 30 days: **ghosted** |
| Past the first stage (assessment, screen, interview) | half the limit (at least 7 days) | 21 days: **stalled** |

Both limits can be changed in Settings. Applications you snoozed as "still
hopeful" are skipped until the snooze ends.

`insights.response_timing` uses your own history to show how long companies
take to answer you. It finds the reply time that 90% of answers arrive
within, once at least 5 of your applications have had an answer.

`insights.ghost_advice` then picks what to do with fixed rules over your own
data, with no AI, so the advice is the same each time you look. The first
rule that fits wins:

1. **You already followed up.** If that was less than 10 days ago, wait. If
   it was longer ago, let it go.
2. **Two months of silence:** let it go.
3. **You're in another process at the same company:** follow up through that
   recruiter.
4. **The application got past the first stage:** follow up. The message
   depends on how far it got.
5. **You know someone there:** follow up through them. A referral is asked
   first, then a recruiter, a coffee chat, an interviewer, and anyone else.
6. **It's still within your usual reply time:** give it a little longer.
7. **This company has answered you before:** follow up once.
8. **Otherwise:** let it go.

When the advice is to let it go, it becomes **reapply next season** if you
reached a recruiter screen or further there, or you know someone who could
refer you. Company names are matched loosely, so the same company written in
slightly different ways in different applications still counts as one.

### Storage

`store.py` holds the SQLite schema and every query:

| Table | What it holds |
|---|---|
| `applications` | the company, role, status, dates, next deadline and notes |
| `events` | every status change, with its date |
| `resume` | the text and what was read from it |
| `analyses` | odds checks |
| `contacts` | the people you know at companies |
| `chats`, `chat_messages` | saved conversations |
| `meta` | settings |

Keeping every status change as a dated event is what makes most of the app
possible: how long a company took to answer, the furthest stage an
application reached before it closed, and how long it's been silent. Imports
mark dates they had to guess as estimates.

New tables are created on startup if they're missing, and new columns are
added by a short list of migrations. So an older database upgrades itself,
after `backup.py` has copied it.

The database uses SQLite's default journal rather than WAL. Writes are small and
rare, so WAL wouldn't be faster in any way you'd notice, and this keeps all your
data in the one file. A request that finds the database busy waits up to 10
seconds.

### Keeping other websites out

There's no sign-in, because the server only listens on your own computer. But any
website open in your browser could still try to send it requests, so
`api.LocalOnly` checks each one first:

- it must be addressed to `127.0.0.1` or `localhost`, which stops a website from
  pointing its own name at your computer;
- anything that changes data must come from the app's own page (or the
  development site on port 5174), going by the `Origin` and `Sec-Fetch-Site`
  headers browsers add. Programs such as `curl`, which send neither, are allowed.

### CSV import

`importer.py` works in two steps:

1. **`preview`** reads the file and guesses each column from its header. It
   handles commas, semicolons or tabs between columns, a byte-order mark,
   US-style dates and status names it doesn't know.
2. **`commit`** matches applications by company and role. New ones are added.
   Ones it already has only ever move forward (Applied → Interview) or close
   (→ Rejected), so an older export can't undo newer progress.

Links that aren't web addresses (Simplify writes "N/A" for jobs without one)
are left out.

**Importing Simplify exports by themselves.** The website calls
`POST /api/simplify/sync` when it opens, every minute while it's open, and
when you switch back to its window. The server then works like this:

1. `importer.newest_export` finds the most recently saved `Simplify*.csv` in
   the watched folder.
2. If the file's name, time and size don't match the last import, the server
   imports it with the guessed columns.
3. It records what it imported, so the same file is never imported twice.

There's no background process, so nothing happens while the app is closed.

### Reminders

`GET /api/reminders` takes the Ghosted advice and keeps the applications
whose advice is to follow up, let go, or reapply. Each reminder's key is the
application plus that advice, such as `42:follow_up`. When you press **Got
it**, those keys are saved as seen, so the pop-up stays quiet until the advice
for an application changes. The saved list drops keys that are no longer due,
so it doesn't grow forever.

### Reading a posting from its link

`postings.fetch` gets the posting's text in the most reliable way available
for each site:

| Site | How it's read |
|---|---|
| Greenhouse, including company careers pages with `?gh_jid=` | Greenhouse's public job API |
| Lever | Lever's public postings API |
| Ashby | Ashby's public job board API |
| Workday | Workday's job API, which often refuses apps. Then the app asks you to paste. |
| Simplify | its links redirect to the company's posting, which is read as above |
| Any other page | the schema.org `JobPosting` data many job pages include for search engines, otherwise the page's visible text, without menus, headers, footers and scripts |

The fetcher only reads public addresses. It refuses this computer and
private network addresses, including after a redirect, and connects to the exact
address it checked. It caps the download at 10 MB, and explains failures in
words, such as "that posting is gone" or "paste the description instead". What it
reads is only used to fill in the form, and you can check and edit it before
running the check.

### Resumes

`resume.py` gets the text out of the file:

- PDFs, with `pypdf`;
- Word files, read directly from the `.docx` file's XML, with no extra
  library;
- plain-text files.

Files over 5 MB are refused, and so are Word files that unpack to far more than a
resume would. It then splits the text into sections and reads the fields with rules. When
the AI is on, its reading is merged in using the checks described above.

### The website

The frontend lives in `frontend/` and uses React 19, TypeScript and Vite,
with [Recharts](https://recharts.org) for the charts.

- **Routing:** each page is a URL hash such as `#/ghosted`, so the server only
  ever has to serve `index.html`.
- **API calls:** `api.ts` is a typed client for every endpoint, and the
  `useAsync` hook in `hooks.ts` loads data for each page.
- **Streaming chat answers:** `askAI` in `api.ts` reads the server's stream, which
  sends the answer one line of JSON at a time as the model writes it.
  Stopping an answer cancels the request, and nothing is saved until an
  answer is complete.
- **Rendering AI answers:** `components/Markdown.tsx` turns the AI's Markdown
  into React elements and never inserts raw HTML.
- **Motion:** `motion.tsx` has the timings and the few animations CSS can't do
  alone, such as cards gliding to a new place, on the browser's own Web
  Animations API. Only position, scale and opacity move, everyday interactions
  finish within 220 ms, and nothing moves if your system asks for reduced motion.
- **Status changes:** they show at once and are saved in the background. If
  saving fails, the card goes back and a message says why.
- **Session:** `session.ts` keeps where you left off in the browser's local
  storage, and ignores anything in it that's no longer valid.
- **Themes:** light and dark come from color variables in `styles.css`. The
  theme follows your system unless you pick one in Settings.

For frontend work, run the server, then:

```bash
cd frontend && npm run dev
```

That serves the site at http://127.0.0.1:5174, reloads it as you edit, and
forwards `/api` to the server on 8100.

### API

Everything the website does goes through these endpoints. FastAPI also
documents them at http://127.0.0.1:8100/docs.

| Area | Endpoints |
|---|---|
| Applications | `GET/POST /api/applications`, `GET/PATCH/DELETE /api/applications/{id}`, `POST …/status`, `…/restore` (undo), `…/snooze`, `…/followed-up` |
| Import | `POST /api/import/preview`, `POST /api/import/commit`, `GET /api/simplify`, `POST /api/simplify/sync` |
| Reminders | `GET /api/reminders`, `POST /api/reminders/seen` |
| Showcase | `GET /api/overview`, `POST /api/brag` |
| Ghosted | `GET /api/ghosts`, `POST /api/ghosts/confirm` |
| People | `GET/POST /api/contacts`, `DELETE /api/contacts/{id}` |
| Resume | `GET/POST/DELETE /api/resume`, `GET /api/resume/text`, `PUT /api/profile` |
| Odds | `GET/POST /api/odds`, `POST /api/odds/fetch` (posting from a link), `GET/DELETE /api/odds/{id}`, `POST …/rescore`, `POST …/summary` |
| Ask AI | `GET/POST /api/chats`, `GET/DELETE /api/chats/{id}`, `POST /api/chats/{id}/messages` (streamed) |
| Settings | `GET/PUT /api/settings`, `GET /api/ai/status`, `GET /api/meta` |

## Project layout

```
main.py                   starts the server (port 8100)
requirements.txt          what the app needs; requirements-dev.txt adds what the tests need,
                          requirements-mac.txt the Mac app's window
showcase/
  api.py                  the web API, and serves the built website
  store.py                SQLite: schema, migrations, every query
  backup.py               daily and before-upgrade copies of the database, restoring one
  paths.py                where the database lives on each system
  models.py               statuses, stage order, date parsing, contact kinds
  resume.py               resume text from PDF/Word/text, rule-based reading, AI merge
  skills.py               ~150 skills, their aliases, and the skills each implies
  odds.py                 posting requirements, hard requirements, fit score, verdict
  insights.py             showcase numbers, funnel, ghost detection, reply timing, advice
  importer.py             CSV import (Simplify or any spreadsheet), finding new Simplify exports
  postings.py             a posting's text from its link; Simplify links
  ai.py                   Ollama client, fallback, prompts, number checks, streaming
  chat.py                 Ask AI: the facts the model gets, conversation history
  watch.py                the listings watcher; runs on its own, not part of the server
  window.py               the app's own window on a Mac
frontend/src/
  App.tsx                 the page shell, menu and AI status
  api.ts                  typed client for the API
  pages/                  Showcase, Applications, Ghosted, Odds, Ask AI, Resume, Settings
  motion.tsx              animation timings and helpers
  places.ts, deadline.ts, session.ts
                          countries and states from locations, time left, where you left off
  components/             the board, timeline and place filter, ⌘K (Palette.tsx), application
                          panel, CSV import, people you know, the pop-up when you open the
                          app (WhileAway.tsx), Markdown, shared UI
frontend/tests/           tests for places, deadlines and the saved session
deploy/                   the optional Mac app (build script, what it does, its icon), and the
                          Raspberry Pi setup for the listings watcher
tests/                    unit and API tests, with a fake Ollama server
docs/screenshots/         the images in this README
```

## Tests

The tests need one more package, a test client:

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
```

```bash
.venv/bin/python -m unittest discover -s tests -t .
```

There are 203 tests. They use a made-up student's resume, job posting and
Simplify-style CSV (`tests/support.py`), and a fake Ollama server
(`tests/fake_ollama.py`) that answers like the real one, streaming included.
They never touch your own data.

| File | What it covers |
|---|---|
| `test_core.py` | statuses and dates, skill matching, resume reading, the odds score and verdict, CSV import and re-import, ghost detection |
| `test_behavior.py` | PDF resumes, editing history, messy CSVs, ghost limits and reply timing, kinds of roles, verdicts that depend on your profile, and API edge cases |
| `test_ai.py` | request format, the retry for older models, the fallback, the connection cache, and that invented skills, highlights and numbers are dropped |
| `test_advice.py` | the advice for each silent application, the follow-up message, matching company names, the people you know, upgrading an older database |
| `test_chat.py` | the facts the chat gets, trimming the conversation, the number check, streaming and saving answers, an answer cut off partway |
| `test_simplify.py` | Simplify links, importing new exports from a folder, reminders, reading postings from a link (served by a local test server), and refusing private addresses |
| `test_watch.py` | the watcher's filters, and that each new listing is sent once, even when a check or notification fails |
| `test_safety.py` | backups and restoring, file permissions, refusing requests from other websites, files built to fill memory, starting up |
| `test_api.py` | the whole API end to end with the AI off, including deadlines and undo |

The website's own logic (places, deadlines and the saved session) has 7 more
tests, which need Node 22.18 or newer:

```bash
cd frontend && npm test
```
