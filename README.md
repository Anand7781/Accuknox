# AccuKnox AI Security Engineer Trainee Assignment

**Problem Statement 1: REST API Ingestion, Score Visualization, and CSV-to-SQLite Import**

**Candidate:** Anand Katkade  
**Repository:** [https://github.com/Anand7781/Accuknox](https://github.com/Anand7781/Accuknox)

---

## Overview

This repository contains the submission-ready Python implementation for Problem Statement 1 inside the [`application/`](application/) package:

1. **Books Pipeline (`books`):** Fetches book records from the Open Library REST API, normalizes metadata, atomically stores them in SQLite (`INSERT OR IGNORE`), and queries and displays the stored records from SQLite.
2. **Student Scores Pipeline (`scores`):** Ingests student test scores from a configurable API endpoint, validates records, computes the arithmetic mean strictly over valid scores, and generates a publication-quality bar chart PNG (`output/student_scores.png`).
3. **CSV Users Pipeline (`users`):** Ingests and validates user records (`name`, `email`) from `data/users.csv`, enforces schema and RFC email regex rules, and commits unique records into SQLite within an atomic transaction.

---

## Project Structure

```text
application/
├── data/
│   └── users.csv           # Sample users dataset
├── output/                 # Runtime output directory (.gitignore protected)
│   └── .gitkeep
├── src/                    # Application source code
│   ├── __init__.py
│   ├── api_client.py       # Reusable HTTP client with retries & timeouts
│   ├── config.py           # Typed environment and CLI configuration
│   ├── database.py         # SQLite schema initialization and transactions
│   ├── exceptions.py       # Typed domain exceptions
│   ├── main.py             # CLI entrypoint with subcommands
│   ├── models.py           # Frozen domain dataclasses
│   ├── pipelines.py        # Pipeline orchestrations
│   └── validators.py       # Input parsing, normalization, and validation
├── tests/                  # 77 automated offline pytest tests
│   ├── __init__.py
│   ├── conftest.py
│   ├── test_api_client.py
│   ├── test_book_pipeline.py
│   ├── test_config.py
│   ├── test_database.py
│   ├── test_score_pipeline.py
│   ├── test_user_csv_pipeline.py
│   └── test_validators.py
├── .env.example            # Environment configuration template
├── .gitignore
├── pyproject.toml
├── README.md               # Detailed module documentation
└── requirements.txt        # Production dependencies (requests, matplotlib, pytest)
```

---

## Quickstart

### 1. Environment Setup

```bash
cd application
python -m venv .venv

# On Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# On Linux / macOS:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Run Test Suite

```bash
python -m pytest
```
*All 77 automated tests run completely offline with mocked HTTP responses and temporary databases.*

### 3. Run Pipelines

```bash
# 1. Books Pipeline (Fetch from Open Library API -> SQLite -> Display from SQLite)
python -m src.main books --query "python programming" --limit 5

# 2. Users Pipeline (Import validated users from CSV -> SQLite)
python -m src.main users --csv-path data/users.csv

# 3. Student Scores Pipeline (Configurable Score API -> Average -> Bar Chart)
python -m src.main scores --api-url "https://<your-endpoint>/scores"
```

---

## Engineering Principles

- **Idempotency & Deduplication:** SQLite `UNIQUE` constraints and `INSERT OR IGNORE` ensure repeated executions never duplicate rows.
- **Atomic Transactions:** All batch operations run inside `BEGIN IMMEDIATE ... COMMIT` blocks; any error triggers an automatic `ROLLBACK`.
- **Defensive Networking:** Reusable `ApiClient` enforces connect/read timeouts (5.0s, 10.0s) and handles transient failures (429, 5xx) with jittered exponential backoff and `Retry-After` header support.
- **Strict Verification:** Every record is validated before entering business logic or database layers.
- **Fail-Visible Exit Codes:** Returns standard POSIX exit codes (`0` on success, `1` on pipeline error, `2` on argument/config error).
