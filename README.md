# News Intelligence Dashboard

Multi-source RSS crawler + processing pipeline + Streamlit dashboard for public headlines.

## What This Project Does

- Collects headlines from many news RSS feeds.
- Captures `title`, `summary`, `content`, link, publish time, source metadata, and image URL (when available).
- Detects language and translates non-English content to English for consistent analysis.
- Deduplicates, clusters related stories, and computes heuristic confidence scores.
- Shows results in a dashboard with `Top 5`, `Top Clusters`, and `Explorer` views.
- Tracks source health over time and auto-removes persistently unreachable feeds.

## Quick Start

### 1) Install dependencies

```bash
uv sync
```

### 2) Run pipeline

```bash
uv run python run_pipeline.py
```

### 3) Start dashboard

```bash
uv run streamlit run dashboard_app.py
```

## How To Use

### Typical daily workflow

1. Run the pipeline.
2. Open dashboard.
3. Review `Top 5` and `Top Clusters`.
4. Use `Explorer` filters for deeper inspection.

### Source management

Active sources are in `sources.json`.  
Each entry must contain:

- `name`
- `country` (ISO-2, e.g. `US`, `DE`, `FR`)
- `feed_url`
- `reliability_weight` (recommended range: `0.0` to `1.0`)

### Add new sources safely (onboarding guard)

Create `candidate_sources.json` with the same schema as `sources.json`, then:

```bash
uv run python run_source_onboarding.py --candidates candidate_sources.json
```

This runs:

- Removed-source check against `data/removed_sources.json`
- Reachability/HTTP check
- Feed sample quality dry-run (`title` + `link` validity)

Apply accepted candidates:

```bash
uv run python run_source_onboarding.py --candidates candidate_sources.json --apply
```

## Data Outputs

Pipeline writes:

- `data/raw_headlines.jsonl`: collected records after crawl + translation
- `data/processed_headlines.json`: clustered/scored records
- `data/news.db`: SQLite table used by the dashboard
- `data/source_health.json`: per-source health and failure streak state
- `data/removed_sources.json`: auto-removed sources (e.g. repeated 5/5 daily failures)
- `data/source_onboarding_report.json`: onboarding results for candidate sources

## Source Health Rules

- Health updates are once per source per UTC day.
- Consecutive failures increase daily, not per repeated run in one day.
- A source is removed from `sources.json` after 5 consecutive failed days.
- Removed sources stay tracked in `data/removed_sources.json`.

## Project Structure

```text
.
├── run_pipeline.py              # Crawl + process + persist outputs
├── run_source_onboarding.py     # Candidate source quality gate
├── dashboard_app.py             # Streamlit dashboard
├── sources.json                 # Active source list
├── news_crawler/
│   ├── collector.py             # Feed fetching, translation, source health
│   ├── processor.py             # Deduplication, clustering, scoring
│   ├── onboarding.py            # Source onboarding checks
│   ├── sources.py               # Source model/load/save helpers
│   ├── storage.py               # JSON/JSONL/SQLite writers
│   └── translation.py           # Language detection + translation
└── data/                        # Generated outputs
```

## Pipeline Logic (High Level)

1. **Collect**: fetch RSS feeds concurrently.
2. **Translate**: convert non-English text to English.
3. **Validate**: normalize URLs, filter invalid/old records.
4. **Cluster**: group related stories with token/time/topic similarity.
5. **Score**: combine source reliability, corroboration, recency, and coverage streak.
6. **Persist**: save JSON/JSONL + SQLite for dashboard consumption.

## Dashboard Overview

- **Top 5**: highest-ranked stories by selected category.
- **Top Clusters**: searchable table of strongest clusters.
- **Explorer**: row-level inspection with topic/country/confidence filters.

## Development

Format + lint:

```bash
uv run ruff format .
uv run ruff check --fix .
```

## Notes

- Confidence score is heuristic (`0-100`), not factual proof.
- Clustering is dynamic and content-driven; no story-specific hardcoding is required.
