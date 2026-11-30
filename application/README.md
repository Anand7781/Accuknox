# Data Ingestion & Processing Pipelines (Problem Statement 1)

## Overview

A clean, single-process Python 3.11+ CLI application implementing three data pipelines:

1. **`books`**: Fetches book metadata from the Open Library Search API (`https://openlibrary.org/search.json`), validates and normalizes records, persists unique works in SQLite, and displays records queried directly from SQLite.
2. **`scores`**: Fetches student test-score JSON from a configurable API endpoint, validates `0..100` numeric scores, calculates the average from valid records only, and saves a bar chart (`output/student_scores.png`) using Matplotlib's headless `Agg` backend.
3. **`users`**: Reads `data/users.csv`, validates required `name` and `email` columns and email format, and inserts unique users into SQLite inside an atomic transaction.

## Architecture

- `src/config.py`: Pre-execution immutable `AppConfig` validation (HTTPS by default, finite timeouts, max 3 HTTP attempts, book limit `1..100`).
- `src/exceptions.py`: Typed exceptions (`ConfigurationError`, `ApiRequestError`, `ApiResponseError`, `ValidationError`, `DatabaseError`, `CsvError`).
- `src/models.py`: Frozen dataclasses for validated records and summaries.
- `src/api_client.py`: Reusable HTTP client with `(connect, read)` timeouts, bounded retries (max 3) on transient failures (`429`, `500`, `502`, `503`, `504`, timeouts, connection errors), `Retry-After` support, and status checks before JSON parsing.
- `src/validators.py`: Structural API/CSV checks and single-pass record normalization.
- `src/database.py`: SQLite schema (`books` and `users` with `UNIQUE` and `CHECK` constraints), parameterized SQL, `BEGIN IMMEDIATE ... COMMIT` / `ROLLBACK` transactions, and `INSERT OR IGNORE`.
- `src/pipelines.py`: Stage orchestration, chart rendering, and summary reporting.
- `src/main.py`: CLI entry point (`books`, `scores`, `users`) returning `0` on success and non-zero on failure.

## Setup & Installation

```powershell
cd application
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Running Each Pipeline

```powershell
# 1. Book ingestion (Open Library API -> SQLite -> SQLite display)
python -m src.main books --query "python programming" --limit 5 --db-path output/pipeline.db

# 2. Student scores (API -> valid average -> output/student_scores.png)
python -m src.main scores --api-url "https://api.example.com/v1/student-scores" --chart-output output/student_scores.png

# 3. CSV user import (data/users.csv -> SQLite)
python -m src.main users --csv-path data/users.csv --db-path output/pipeline.db
```

## Running Tests

All automated tests run offline with mocked HTTP responses and temporary databases/charts:

```powershell
python -m pytest
```

## Database Verification

```powershell
python -c "import sqlite3; conn=sqlite3.connect('output/pipeline.db'); print('BOOKS:', conn.execute('SELECT id, book_key, title, author, publication_year FROM books ORDER BY id').fetchall()); print('USERS:', conn.execute('SELECT id, name, email FROM users ORDER BY id').fetchall()); conn.close()"
```

## Known Limitations

- Designed as a single-process local CLI application backed by SQLite, not a distributed multi-worker service.
- `books` fetches a single bounded page (`1..100` records).
- `scores` requires a configurable HTTPS endpoint returning `{"students": [{"name": "...", "score": <number>}]}`.
- Existing records matched by unique `book_key` or `email` are preserved (`INSERT OR IGNORE`) rather than overwritten.
