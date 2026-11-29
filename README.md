# Expense Tracker API

A small fintech backend that records business expenses, categorizes them, flags the ones that look risky, and keeps an audit trail of every decision the system makes.

Built with Python, Flask, and SQLAlchemy. It runs on SQLite by default and works with PostgreSQL.

## What it does

- **Records expenses** (vendor, amount, date, description) through a JSON API.
- **Categorizes spend** with simple keyword rules (travel, software, meals, office).
- **Flags risky expenses** for human review:
  - `possible_duplicate`: same vendor, amount, and date as an earlier expense
  - `large_amount`: at or above a configurable review limit (default $1,000)
  - `vendor_outlier`: more than 3x that vendor's average
- **Routes flagged expenses to human review.** Clean expenses are approved automatically; flagged ones become `pending_review` until a person approves or rejects them.
- **Extracts expenses from raw invoice text** (vendor, total, date).
- **Logs every action** (created, categorized, flagged, sent to review, approved or rejected, and who decided) so each decision can be traced.

## Design decisions

- **Money is stored as integer cents.** Floats cannot represent amounts like 0.10 exactly, so amounts are parsed with `Decimal` and stored as integers.
- **Flags never reject an expense on their own.** A flag moves it to `pending_review`, and only a named reviewer can approve or reject it. Rejected spend is left out of the summary totals.
- **Reviews are one-way.** Only `pending_review` expenses can be reviewed, and each can be reviewed once, so the decision history cannot be quietly overwritten.
- **The audit log is append-only.** Nothing in the code edits or deletes entries, so the history stays trustworthy.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run.py            # http://127.0.0.1:5000
pytest                   # run the tests
```

### Using PostgreSQL

```bash
pip install psycopg2-binary
export DATABASE_URL=postgresql+psycopg2://user:password@localhost:5432/expenses
python run.py
```

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/expenses` | Create an expense |
| POST | `/expenses/extract` | Create an expense from raw invoice text |
| POST | `/expenses/<id>/review` | Approve or reject a flagged expense (`decision`, `reviewer`, optional `note`) |
| GET | `/expenses` | List expenses (`?category=software`, `?flagged=true`, `?status=pending_review`) |
| GET | `/expenses/<id>` | Get one expense with its flags |
| GET | `/expenses/<id>/audit` | Get the audit trail for an expense |
| GET | `/summary` | Totals by category (rejected excluded), flagged count, and pending review count |

### Examples

```bash
curl -X POST localhost:5000/expenses -H "Content-Type: application/json" \
  -d '{"vendor": "Delta Airlines", "amount": "2500.00", "date": "2026-11-02"}'

curl -X POST localhost:5000/expenses/extract -H "Content-Type: application/json" \
  -d '{"text": "Vendor: GitHub\nDate: 2026-11-05\nTotal: $99.00"}'

curl "localhost:5000/expenses?status=pending_review"

curl -X POST localhost:5000/expenses/1/review -H "Content-Type: application/json" \
  -d '{"decision": "approve", "reviewer": "dana", "note": "Booked for the conference"}'

curl localhost:5000/expenses/1/audit
curl localhost:5000/summary
```

## Project layout

```
app/
  __init__.py   app factory and config
  models.py     Expense, Flag, AuditLog tables
  services.py   categorization, flag detection, invoice text extraction
  routes.py     the API endpoints
tests/
  test_api.py   20 tests covering the behavior above
run.py          entry point
```

## Ideas for next steps

- Add a `rules` table so categories and the review limit can change without editing code
- Add per-vendor review limits instead of one global limit

- Add pagination to `GET /expenses`
- Add authentication and per-user expenses
- Add database migrations with Alembic
- Import expenses from a CSV file
- Add a Dockerfile

## How it was built

This project was built with AI assistance (Claude). The design decisions above and the tests are meant to be read and understood, not just run.
