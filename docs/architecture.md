# Architecture

```mermaid
flowchart LR
    MO[Met Office text files<br/>17 regions x 7 parameters] -->|fetcher.py<br/>HTTP + retries| P[parser.py<br/>column-aware parsing]
    P -->|loader.py<br/>bulk upsert| DB[(PostgreSQL / SQLite<br/>ClimateRecord, IngestionLog)]
    DB --> API[Django REST Framework<br/>/api/records, /api/series, /api/stats]
    API --> UI[Web page<br/>stripes, chart, year table]
    UI -->|question| CHAT[/api/chat/]
    CHAT -->|1. question to JSON query| LLM[LLM provider<br/>optional]
    CHAT -->|2. ORM query| DB
    CHAT -->|3. figures only| LLM
```

## Request flow for the chat

1. The question is turned into a small JSON query: regions, parameter, period, years and task (highest, lowest, average, trend, value or summary). With an LLM configured, the LLM produces it; otherwise keyword rules do.
2. The query is validated against the regions, parameters and periods that exist, then run with the Django ORM. The LLM never writes SQL.
3. The computed figures, and only those, are given to the LLM to write a short answer. Without an LLM, a template sentence is used. If the LLM fails, the app falls back to the template.

## Data model

| Model | Purpose |
|---|---|
| `Region` | 17 Met Office regions (slug used in the file URL, display name) |
| `Parameter` | 7 measures with units |
| `ClimateRecord` | One value per region, parameter, year and period; unique on all four; `NULL` when not yet published |
| `IngestionLog` | One row per download attempt: status, rows saved, source "Last updated" date, error message |
