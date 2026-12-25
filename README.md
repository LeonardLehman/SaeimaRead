# SaeimaRead

A web app showing what the Latvian parliament (Saeima) discusses, member by member:
the newly elected 15th Saeima, and the 12th–14th Saeima (2014–2026) for comparison: speeches and
per-deputy votes. Video is not used. The interface is in Latvian and English (button at the top right).

## Launch

On Windows, with Docker Desktop running, double-click `launch.cmd` (or run it from a terminal):

```
launch.cmd            start the app and open http://localhost:8731
launch.cmd --update   fetch new sittings for every term and rebuild the database, then start
launch.cmd --back     go back to the database from before the last update, then start (run it once more to go forward again)
launch.cmd --stop     stop the app
```

The launcher window stays open with the app's log for as long as the app runs; press
Ctrl+C there to stop it.

To get the newest sittings while the app runs, use **Methods → Update the data → Fetch the
newest sittings**. It crawls the current term, rebuilds the database and swaps it in; reload
the page when it says so. The app listens on this computer only (127.0.0.1).

The database is not in the repository. On the first start the launcher builds it
by crawling saeima.lv politely: four terms take over an hour; later updates reuse the
download cache in `data/raw/` and only fetch new sittings.

An update does not trust what it gets. A page that fails is tried again, then its saved copy is used. If more than a
tenth of the known sittings are missing from saeima.lv, or the new database has lost a tenth of a term's speeches, the
update stops and nothing is replaced (`docker compose run --rm update python -m saeimaread.update --force` accepts it). Only one update
runs at a time. The database from before the last update stays in `data/saeima.previous.db`.

Elsewhere, the same with Docker Compose:

```
docker compose run --rm update     # build or refresh data/saeima.db
docker compose up --build          # serve it at http://localhost:8731 (Ctrl+C stops it)
```

Port 8731 is set in `docker-compose.yml` (`ports`) and the `PORT` variable in the `Dockerfile`.
The app answers only to `localhost` and `127.0.0.1`, so other web pages cannot reach it through a domain
of their own; add names with the `SAEIMA_HOSTS` variable (comma-separated) if you serve it elsewhere.

The container reads its own copy of the database, made on the first start and again only when `data/saeima.db`
has changed (`saeimaread/live.py`). Finished pages are kept in memory until the data changes (`app/cache.py`).
The model for searching by meaning takes about 900 MB; it is loaded when needed and let go after 15 minutes without a search.

The box at the top finds members, parties, topics and bills while you type (press `/` to reach it); Enter searches the
speeches. The address of a page holds its term, search and filters, so a copied link opens the same view.

## Tabs

| Tab | What it shows |
|---|---|
| Overview | where to start: the last sitting, a deputy, a bill, the promises, a question; sittings, speeches, words; topic shares vs the previous term; who talks most; each party's agenda (heatmap); new vs returning members; topic mix per sitting |
| AI research | what the AIs looked into last, newest first and grouped by day: bills, election promises and questions, each with the time, the model, a short summary and a link to the full answer; the tab counts what is new since your last visit |
| Trending | rising/falling topics in the latest N sittings, rising words (log-odds), every topic over the term; **Last sitting**: what one sitting day decided (laws passed, readings, rejections) and debated (topics against their usual share, items, words that stood out), with every earlier day a click away |
| Topics | per topic: words by party, which side parties argued, over time, top members, agenda items |
| Members | everyone, only the newly elected or only the returning; sortable; the party opens its page; each member has a page of their own; names match without diacritics; per member: age, years in the Saeima, words per year in the Saeima, topics, activity, positions, votes cast, how they voted in every vote (searchable; for, against, absent, against their party), loyalty to party, closest voters in other parties, distinctive words, earlier terms, every speech with its key quote highlighted |
| Seat map | the real seating plan (saeima.lv seat chart) with each seat labelled "A. Surname"; find a seat by name; colour by party, new vs returning, words, words per year, age, years in the Saeima, heat, loyalty |
| Bills | every debated bill and draft decision with its Titania number and how far it got (passed the 1st reading, became law, rejected, sent back by the President), filtered by state and sortable by any column; per bill: stages and results, the explanatory memo (anotācija), who argued what, how each party voted, every speech, and AI context imported from an LLM; bills an AI has analysed carry an **AI** badge here and wherever else bills are listed |
| Votes | which parties vote together (whole term or by year), how united each party is, who votes differently from their party most often, the votes on which parties were least united; **Find a vote**: every vote by title, bill number, kind, result or year; click a vote for every deputy's choice |
| Ask the archive | a question in your own words, answered by Claude only from the speeches found, with a word-for-word quote and a link for every statement |
| Parties | what each party does: seats, share of the debate against share of the seats, votes, bills handed in, the vote of confidence; per party its topics, top speakers, bills, activity over time, who it votes like, promises and fact-checks |
| Promises | each party's election programme (2018, 2022, 2026) cut into promises; the closest passages from the party's own deputies and from others, found by meaning; related bills and the party's vote; AI verdicts (kept, acted against it…) with sources once imported |
| Search speeches | **Words**: full-text search across all terms; **Meaning**: passages close in meaning, found by a local language model; term/party/topic filters; key quotes highlighted |
| Sittings (link at the foot of the page) | every downloaded sitting: transcript type, counts, votes linked, label source, failures |
| Methods (link at the foot of the page) | how labels are made, accuracy of the automatic labels against hand labels, caveats; **Update the data** button; stored AI answers (list, delete, download all as a backup, restore) |

Tables sort by a click on a column heading (the arrow, where the heading is itself a link); rows and names open their pages.
A number in a party or term heatmap opens the speeches behind it.

## Adding context with AI

Every bill (Bills tab) and every party's promises (Promises tab) has one row of AI tools.

**Ask Claude** has Claude read the export, search the web and answer in the import format. A
run takes a few minutes; you can leave the page, and you can stop it. The answer goes through the same
checks as an import. The **⚙** next to it (or Methods → Claude settings) chooses how it runs:

- **Claude Code on this computer** (the default): uses your Claude login and plan, so runs count toward
  the plan's usage limits and use no API tokens. The app runs in Docker and cannot start programs on the
  host, so `launch.cmd` also starts a small bridge, `tools/claude-bridge.ps1`, that stops with the
  launcher window. The app leaves a request in `data/claude-queue/` (git-ignored), the bridge runs
  `claude -p` for it with only WebSearch and WebFetch (no shell, no files, no MCP servers, none of your
  Claude Code settings, `ANTHROPIC_API_KEY` removed) and the app reads its output as it streams.
  Claude Code must be installed and signed in: if the settings' check says it is not, open a terminal,
  run `claude` and type `/login`.
- **Anthropic API key**: paid per token in the Claude Console, separately from a Claude plan. Paste the
  key in the settings (it is checked with the API, then kept in `data/secrets/`, git-ignored and left
  out of the Docker image; only its last four characters are shown again), or put
  `ANTHROPIC_API_KEY=...` in a `.env` file next to `docker-compose.yml` (also git-ignored). Before a
  run it shows a rough cost; the real cost is stored with the answer. New API accounts have low rate
  limits that a large bill can exceed (error 429).

**Model and effort.** Choose which Claude model answers and how hard it thinks: in the box that opens
before a run, on the Ask the archive page, or in the Claude settings (⚙). The choice is kept for the next
runs. Models: Fable 5.2, Opus 5.6 (the default), Opus 5.5, Sonnet 5.6 and Haiku 5.5. Effort: low, medium,
high, very high, maximum, or automatic (high for bills and promises, medium for the archive). More effort
takes longer and uses more of your plan, or costs more with an API key. Every answer shows its model and
effort, so the same question can be asked twice and the answers compared.

**Any other chat LLM** (Claude, ChatGPT, Gemini), by hand:

1. **Export file** downloads one Markdown file; **Copy** puts the same text on the clipboard. It holds
   instructions, the official context first (the bill's explanatory memo and Titania status, or the
   election programme), the speeches or evidence, and the exact JSON format to answer in. The
   instructions tell the model to summarise from the official memo first, search the web only for what
   happened outside the Saeima, prefer official sources and public media, cite every statement, never
   invent URLs, quote speeches word for word and judge every party by the same standard.
2. Bring the answer back with **Import file**, or copy the chat's reply and click **Paste answer** (if the
   browser does not allow reading the clipboard, a box opens to paste into). The bare JSON or a reply
   with a JSON block both work.

Every answer is checked: the format, every speech id and bill number, quotes that must appear word for
word, a source for every judged claim, valid URLs. Problems are dropped or downgraded and listed as
warnings. Answers are stored in `data/enrichments/` (kept out of git), shown as AI-written next to the
Saeima's data, never replace it, and can be deleted in Methods.
When a rebuild gives speeches new numbers (an edited transcript replaces the unedited one, say), the ids cited in the
stored answers are moved along by speaker and text (`saeimaread/relink.py`).

**Fact-check statistics.** The claims the AI checked in debates on bills are added up per member (Members table and
profile) and per party: supported, disputed, false, unverifiable. A bill with several answers counts once, by its
newest one. Counts only, no percentages: only analysed
bills are covered and the AI picks the claims, so the figures do not measure who is more truthful.

**Votes cast** in Members and Parties is the share of all real votes held while a member had a seat, so absences count.
The records do not say why somebody was absent. Dates of mandates given up and taken back are not published; somebody
missing from the vote lists for more than five voting days in a row counts as not having the seat.

**Several AIs.** The newest answer of each AI (model, effort, and whether it came from the API, a file or the
clipboard) is kept. Buttons above the AI context choose which one to show; **Compare** puts two side by
side: for a bill, the counts, where the speakers' stances differ (with the rules' reading and the recorded
vote), the summaries and outcomes, and which web sites each used; under each speech, both stances and
both sets of fact-checks. For promises, how often the verdicts agree, a table of verdict A against
verdict B, and a filter for the promises where they disagree, with both reasons.

A debate of more than 60,000 words does not fit whole: its longest speeches are cut, and both the file and the bill's
page say so and by how much. A sentence the AI quotes is shown first under each speech, with a mark for whether it stands
there word for word. An answer in the other language of the app is labelled.

The answers in `data/enrichments/` exist nowhere else. **Methods → AI answers → Download all** saves them as one zip file;
**Restore from a backup** brings back those that are missing, after the same checks as an import, and changes none that are there.

## Ask the archive

Claude turns the question into search terms, the app searches the speeches on this computer (by meaning and by
word), and Claude answers from the passages found, without the web. The app then compares every quote with the
speech and deletes statements whose quote is not there word for word. The search can miss speeches.

## Votes of the 12th–14th Saeima

```
python -m saeimaread.votes            # about 25,000 Titania pages, one a second: ~7 hours, once
python -m saeimaread.votes --status   # how many are in
```

It can be stopped and started again; what is there is kept. The votes join the app at the next update
(**Methods → Update the data**).

## Languages

Texts stand in `app/static/app.js` as ``L`English text` ``; `lv.js` holds the Latvian ones, and a test checks that
none is missing. Speeches, titles and stored AI answers stay in the language they were written in.

## Meaning search and the promise tracker

Every debate speech is cut into ~60-word passages and embedded with
`paraphrase-multilingual-MiniLM-L12-v2` (Apache-2.0, 50+ languages including Latvian), run on the CPU
with ONNX through `fastembed`. Nothing leaves the computer. The model (~220 MB) is downloaded to
`data/models/` on the first run, and embedding the whole archive (~180,000 passages) takes about an hour;
later updates embed only new speeches. Promises are programme sentences that commit to something
(“samazināsim…”, “ieviest…”, targets). The evidence is what deputies *said*; whether a promise was *kept*
is left to the LLM round trip, which has to cite sources.

## Pipeline (without Docker)

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m saeimaread.update            # crawl -> parse -> context -> label -> audio -> db -> embed -> promises
.venv/Scripts/python -m uvicorn app.server:app --port 8731
```

| Module | Does |
|---|---|
| `crawl` | 15th Saeima sitting pages (edited or unedited transcript, Titania agenda + per-deputy votes); 12th–14th Saeima transcript lists; deputy lists and profiles (terms served with dates → new/returning, years in the Saeima); seating chart; birth years (CVK 2026 candidate data, Wikidata for earlier members) |
| `context` | CVK election programmes (2018, 2022, 2026); every sitting's Titania agenda (bill numbers; `bills.py` uses them to tell bills with the same title apart); the 15th Saeima's bill pages and explanatory memos (older terms: fetched when a bill is opened) |
| `votes` | the individual votes of the 12th–14th Saeima (run by hand, resumable) |
| `parse` | speaker turns from both transcript formats, chair separated, agenda items, vote results in the text, faction on the day |
| `label` | topic / role / position / heat / key quote by keyword and phrase rules, or hand/Claude labels where present; links each speech to the vote it argued about |
| `analyze` | optional: label a sitting with Claude (`--sitting ID`, needs `ant auth login` or `ANTHROPIC_API_KEY`) |
| `audio` | voice intensity for sittings pinned with `"audio": true` in `sittings.json` |
| `db` | `data/saeima.db`: SQLite with an FTS5 index, word counts for trends, voting statistics, bills and the speeches about each |
| `embed` | passage vectors for the meaning search (`data/embeddings/`), incremental |
| `promises` | promises from the programmes, with debate evidence and related bills (`data/index/promises.json`) |
| `archive` | Ask the archive: search plan, search, checks on the answer |
| `llm` | the export files and the import checks for the LLM round trip |

`sittings.json` pins per-sitting settings. 10 December 2026 stays on the unedited transcript
(timestamps for the audio) and uses the hand labels in `data/annotations/`.

## Font

The app uses Google Sans (SIL Open Font License 1.1, `app/static/fonts/OFL.txt`), served from the app
itself, so pages make no requests to Google.

## Tests

```
.venv/Scripts/python -m unittest discover -s tests
```

## Caveats

See the Methods tab. In short: the automatic labels are approximate (accuracy shown in the
app); per-deputy votes of the 12th–14th Saeima are there only as far as they were downloaded; the seating plan exists only for
the current chamber; birth years before 2026 come from Wikidata and are missing for some
former deputies; two different people with exactly the same name would be merged; the CVK archive has
no programmes for 2014, so the promise tracker starts with the 13th Saeima; meaning search is weaker on
rare terms and names than word search; imported AI context is checked for format and quotes, not truth.
