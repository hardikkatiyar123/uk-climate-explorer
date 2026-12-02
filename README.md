# UK Climate Explorer

A Django application that downloads the Met Office **UK and regional climate series**, parses them into a database, serves them through a REST API, and shows them on an interactive web page with an LLM-powered chat.

**Live demo:** https://uk-climate-app.onrender.com · **API docs:** `/api/docs/`

Architecture overview: [docs/architecture.md](docs/architecture.md)

## What it does

| Requirement | Where it lives |
|---|---|
| Project setup | Django 5.2 + Django REST Framework, settings from environment variables (`config/settings.py`) |
| Data parsing | `climate/services/parser.py`: robust parser for the Met Office text format |
| Data modelling | `climate/models.py`: `Region`, `Parameter`, `ClimateRecord`, `IngestionLog` |
| REST API | `climate/views.py`: filtering, pagination, statistics, OpenAPI/Swagger docs |
| Frontend | `climate/templates`, `climate/static`: climate stripes, charts, year table, CSV download |
| LLM chat | `climate/services/chat.py`: answers questions using only figures from the database |
| Docker | `Dockerfile`, `docker-compose.yml` (app + PostgreSQL), `entrypoint.sh` |
| Deployment | `render.yaml` (one-click Render Blueprint); works on any Docker host |
| Tests and CI | 39 pytest tests (`climate/tests`), GitHub Actions (`.github/workflows/ci.yml`) |

Data source: 17 regions × 7 parameters (max/min/mean temperature, sunshine, rainfall, rain days ≥1 mm, days of air frost), monthly, seasonal and annual values, about 270,000 values in total.

## Quick start (local, no Docker)

Requires Python 3.11 or newer.

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Mac/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env              # Windows: copy .env.example .env
python manage.py migrate
python manage.py load_metoffice --all   # downloads all 119 files (about 1 minute)
python manage.py runserver
```

Open http://127.0.0.1:8000. API docs are at http://127.0.0.1:8000/api/docs/.

Create an admin login for `/admin/` with `python manage.py createsuperuser`.

## Run with Docker

```bash
docker compose up --build
```

This starts PostgreSQL and the app (Gunicorn) at http://localhost:8000. On start the container runs migrations and downloads any Met Office datasets that are not in the database yet, in the background; the page shows a notice until data is ready. A failed download is retried on the next start.

## Loading data

```bash
python manage.py load_metoffice --all                         # everything
python manage.py load_metoffice --region UK Scotland --parameter Tmax Rainfall
python manage.py load_metoffice --all --if-empty              # only if the DB is empty
python manage.py load_metoffice --all --only-missing          # only datasets not loaded yet
python manage.py load_metoffice --all --from-dir ./data       # offline, files named Tmax_UK.txt etc.
```

Re-running is safe: values are upserted (insert or update on the unique key region + parameter + year + period), so the command can be scheduled to refresh the data. Every download is recorded in `IngestionLog` (visible in the admin and at `/api/ingestion-logs/`).

## API

Interactive documentation: `/api/docs/` (Swagger) and `/api/redoc/`. Schema: `/api/schema/`.

| Endpoint | Description |
|---|---|
| `GET /api/regions/` | The 17 regions |
| `GET /api/parameters/` | The 7 parameters with units |
| `GET /api/records/` | Raw values. Filters: `region`, `parameter`, `period` (comma-separated), `year`, `year_from`, `year_to`, `has_value`. Paginated (`page`, `page_size` ≤ 5000) |
| `GET /api/series/` | Chart-ready series per region: `?region=UK,Wales&parameter=Rainfall&period=sum` |
| `GET /api/stats/` | Mean, highest, lowest, trend per decade, last 10 years vs 1961–1990 |
| `POST /api/chat/` | `{"question": "What was the wettest year in Wales?"}` |
| `GET /api/ingestion-logs/` | Download history |
| `GET /api/health/` | Status, record counts, data freshness |

Examples:

```bash
curl "http://localhost:8000/api/records/?region=Scotland&parameter=Tmax&period=jul&year_from=2000"
curl "http://localhost:8000/api/stats/?region=UK&parameter=Tmean&period=ann"
curl -X POST http://localhost:8000/api/chat/ -H "Content-Type: application/json" \
     -d '{"question": "How has UK summer temperature changed since 1960?"}'
```

Periods: `jan`…`dec`, `win` (Dec–Feb), `spr`, `sum`, `aut`, `ann`.

## LLM chat

The chat works in two modes:

- **LLM mode** (when an API key is configured): the LLM converts the question into a small JSON query (regions, parameter, period, years, task). The app validates it against known values, runs the query with the Django ORM, and the LLM writes the answer **using only those numbers**.
- **Basic mode** (no key, or if the LLM call fails): keyword rules extract the same JSON query and a template writes the answer.

The LLM never writes SQL and never sees anything except the computed figures. This prevents SQL injection and invented numbers, and the chat keeps working if the LLM provider is down.

Configure with environment variables (see `.env.example`):

```bash
# Google Gemini (has a free tier; key from Google AI Studio)
LLM_PROVIDER=openai
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_API_KEY=your-gemini-key
LLM_MODEL=gemini-3.8-flash   # use the current model name shown in Google AI Studio

# or Anthropic Claude
LLM_PROVIDER=anthropic
LLM_API_KEY=sk-ant-...
LLM_MODEL=claude-haiku-5-5
```

Any OpenAI-compatible API (OpenAI, Groq, Ollama, etc.) works with `LLM_PROVIDER=openai`. The chat endpoint is rate-limited (20 requests per minute per client by default, `CHAT_RATE_LIMIT`).

## Deploying to Render

1. Push this repository to GitHub.
2. On [render.com](https://render.com): **New → Blueprint**, then choose the repository. `render.yaml` creates the web service (Docker) and a PostgreSQL database.
3. Optionally add the `LLM_*` variables in the service's **Environment** tab.
4. After the first deploy, the data downloads in the background (about a minute).

The app also runs on any VM with Docker (AWS EC2, Google Cloud, Azure): clone the repository and run `docker compose up -d --build`.

## How it works

### Parsing (`climate/services/parser.py`)

Each Met Office file has a few description lines, a header row (`year jan feb … dec win spr sum aut ann`) and one row per year. Two details matter:

1. **Missing values come in two forms.** Old seasons use `---`, but the current, incomplete year has blank cells. Splitting that row on whitespace would shift values into the wrong months. When a row has fewer values than the header, the parser reads each cell by its column position instead (values are right-aligned under their header names). The tests cover this with a sample of the real file.
2. **The header is found, not assumed.** The parser looks for the line starting with `year`, so a change in the number of description lines does not break it. The "Last updated" date from the header is stored in `IngestionLog`.

### Data model (`climate/models.py`)

`ClimateRecord` stores one row per region × parameter × year × period ("long" format) rather than one column per month. This keeps queries like "July maximum temperature in Scotland since 1990" to a single filter, makes charting simple, and means new periods need no schema change. A unique constraint on (region, parameter, year, period) makes loading idempotent, and composite indexes cover the common filters. Missing values are stored as `NULL`, not zero.

### Loading (`climate/services/loader.py`)

Files download in parallel threads (network-bound) while database writes run one at a time (safe for SQLite). Each file is upserted in a transaction with `bulk_create(update_conflicts=True)`. A failed file is logged and skipped, so one bad download never stops the rest.

### Frontend

A single page that uses only the public API: region/measure/period selectors, "climate stripes" (one coloured stripe per year), summary statistics, a Chart.js line chart with a 10-year rolling average and optional comparison region, a detail table for any year, CSV download, and the chat. It supports light and dark mode and works on mobile. The selection is kept in the URL, so views can be shared.

## Tests

```bash
pytest
```

The tests cover the parser (including the partial-year alignment), idempotent loading, download failures, API filters and statistics, chat intent extraction, and the LLM path with a mocked provider. They run offline. GitHub Actions runs them, plus a Docker build, on every push and pull request.

## Project structure

```
config/                 Django project (settings, URLs)
climate/
  constants.py          Regions, parameters, periods
  models.py             Database models
  services/
    parser.py           Met Office text format → records
    fetcher.py          HTTP download with retries
    loader.py           Parse + upsert + log
    analytics.py        Statistics (trend, extremes, baseline)
    chat.py             Question answering (LLM or rules)
  management/commands/load_metoffice.py
  views.py, urls.py, serializers.py, filters.py
  templates/, static/   Frontend
  tests/                pytest suite
Dockerfile, docker-compose.yml, entrypoint.sh, render.yaml
```

## Possible improvements

- Schedule a monthly refresh (Render cron job or Celery beat) since the Met Office updates the files monthly.
- Cache `/api/series/` and `/api/stats/` responses (they only change after a refresh).
- Add the rank-ordered files and district-level series.
- Stream chat answers token by token.

## Data licence

Contains Met Office data © Crown copyright, used under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
