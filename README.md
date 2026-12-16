# SaeimaRead

A web app showing what the Latvian parliament (Saeima) discusses, member by member:
the newly elected 15th Saeima in full (speeches and per-deputy votes), and the 12th–14th
Saeima (2014–2026) for comparison. Video is not used.

## Launch

On Windows, with Docker Desktop running, double-click `launch.cmd` (or run it from a terminal):

```
launch.cmd            start the app and open http://localhost:8731
launch.cmd --update   fetch new sittings and rebuild the database, then start
launch.cmd --stop     stop the app
```

The database is not in the repository. On the first start the launcher builds it
by crawling saeima.lv politely: four terms take over an hour; later updates reuse the
download cache in `data/raw/` and only fetch new sittings.

Elsewhere, the same with Docker Compose:

```
docker compose run --rm update     # build or refresh data/saeima.db
docker compose up -d --build       # serve it at http://localhost:8731
```

Port 8731 is set in `docker-compose.yml` (`ports`) and the `PORT` variable in the `Dockerfile`.

## Tabs

| Tab | What it shows |
|---|---|
| Overview | sittings, speeches, words; topic shares vs the previous term; who talks most; each party's agenda (heatmap); new vs returning members; topic mix per sitting |
| Trending | rising/falling topics in the latest N sittings, rising words (log-odds), every topic over the term |
| Topics | per topic: words by party, which side parties argued, over time, top members, agenda items |
| Members | newly elected first; sortable; names match without diacritics; per member: age, years in the Saeima, words per year in the Saeima, topics, activity, positions, votes cast, loyalty to party, closest voters in other parties, distinctive words, earlier terms, every speech with its key quote highlighted |
| Seat map | the real seating plan (saeima.lv seat chart) with each seat labelled "A. Surname"; find a seat by name; colour by party, new vs returning, words, words per year, age, years in the Saeima, heat, loyalty |
| Search speeches | full-text search across all terms with term/party/topic filters; key quotes highlighted |
| Sessions | every downloaded sitting: transcript type, counts, votes linked, label source, failures |
| Methods | how labels are made, accuracy of the automatic labels against hand labels, caveats |

## Pipeline (without Docker)

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m saeimaread.update            # crawl -> parse -> label -> audio -> db
.venv/Scripts/python -m uvicorn app.server:app --port 8731
```

| Module | Does |
|---|---|
| `crawl` | 15th Saeima sitting pages (edited or unedited transcript, Titania agenda + per-deputy votes); 12th–14th Saeima transcript lists; deputy lists and profiles (terms served with dates → new/returning, years in the Saeima); seating chart; birth years (CVK 2026 candidate data, Wikidata for earlier members) |
| `parse` | speaker turns from both transcript formats, chair separated, agenda items, vote results in the text, faction on the day |
| `label` | topic / role / position / heat / key quote by keyword and phrase rules, or hand/Claude labels where present; links each speech to the vote it argued about |
| `analyze` | optional: label a sitting with Claude (`--sitting ID`, needs `ant auth login` or `ANTHROPIC_API_KEY`) |
| `audio` | voice intensity for sittings pinned with `"audio": true` in `sittings.json` |
| `db` | `data/saeima.db`: SQLite with an FTS5 index, word counts for trends, voting statistics |

`sittings.json` pins per-sitting settings. 10 December 2026 stays on the unedited transcript
(timestamps for the audio) and uses the hand labels in `data/annotations/`.

## Tests

```
.venv/Scripts/python -m unittest discover -s tests
```

## Caveats

See the Methods tab. In short: the automatic labels are approximate (accuracy shown in the
app); per-deputy votes are loaded for the 15th Saeima only; the seating plan exists only for
the current chamber; birth years before 2026 come from Wikidata and are missing for some
former deputies; two different people with exactly the same name would be merged.
