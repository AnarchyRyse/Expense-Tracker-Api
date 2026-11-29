# Walkthrough

A guide for understanding this project well enough to explain it. Read the code alongside this file.

## The life of one request

`POST /expenses` with `{"vendor": "Delta Airlines", "amount": "2500", "date": "2026-11-02"}`:

1. **`routes.py: create_expense`** checks the required fields, then converts the amount and date. Bad input returns a 400 with a clear message.
2. **`services.py: to_cents`** turns "2500" into 250000 using `Decimal`, not a float.
3. **`routes.py: _save_expense`** creates the `Expense`, assigns a category with `categorize`, and calls `flush()` so the row gets an id.
4. **`services.py: detect_flags`** compares it to earlier expenses (duplicate, large amount, vendor outlier).
5. Each flag becomes a `Flag` row and an audit entry.
6. **Status:** with flags, the expense becomes `pending_review`. Without flags, it is `approved` automatically. Either way, that decision is logged.
7. Later, `POST /expenses/<id>/review` lets a named person approve or reject a pending expense, and that is logged too.

## File by file

- **`app/__init__.py`** builds the Flask app. It reads `DATABASE_URL` so the same code runs on SQLite locally and PostgreSQL elsewhere.
- **`app/models.py`** defines three tables: `Expense`, `Flag`, and `AuditLog`.
- **`app/services.py`** holds the logic with no web code in it: categorizing, money conversion, flag rules, and invoice text extraction. This makes it easy to test.
- **`app/routes.py`** holds the HTTP layer: validation, status codes, and JSON.
- **`tests/test_api.py`** checks the behavior end to end through the API.

## Decisions worth being able to explain

- **Why integer cents?** Floats cannot store values like 0.10 exactly, and money errors add up. Integer cents are exact.
- **Why `flush()` before flagging?** The duplicate check queries other expenses and the flags need the new expense's id. `flush()` sends the insert to the database so the id exists, but the transaction only becomes permanent at `commit()`.
- **Why do flags send an expense to review instead of rejecting it?** A rule can be wrong, such as a legitimate $2,500 flight. A person makes the final call, and the system keeps the reasoning.
- **Why is the audit log separate from the expense?** The expense shows the current state; the log shows how it got there and who made each decision. Nothing in the code edits or deletes log entries.
- **Why only allow one review?** It stops a decision from being silently overwritten. A second review returns 409 Conflict.
- **Why keep `services.py` separate from `routes.py`?** The rules can change or be tested without touching the web layer.

## Known limits (say these before an interviewer asks)

- Categorization is keyword matching. It misses vendors it does not know and has no learning.
- Invoice extraction uses simple patterns that only work on tidy text, not real PDFs or photos of receipts.
- There is no authentication. The `reviewer` field is a name typed by the caller, not a verified identity.
- The duplicate and outlier checks scan all of a vendor's expenses, which would need indexes and limits at real scale.
- Tables are created with `create_all`, so changing a column needs a migration tool like Alembic. If you ran an earlier version, delete `instance/expenses.db` before starting this one.

## Questions to practice

1. Walk me through what happens when someone posts an expense.
2. Why did you store money as cents?
3. How would you stop two reviewers approving the same expense at the same moment?
4. How would you change this to handle a million expenses?
5. What would you build next, and why?
